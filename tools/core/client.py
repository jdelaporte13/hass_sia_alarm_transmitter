"""SIA Client orchestrator with connection management and buffering.

Main client class that integrates all components for SIA DC-03 protocol communication.
Based on SPECIFICATION_PROTOCOLE_SIA_SOMFY.md v1.7.
"""

import asyncio
import logging
from enum import Enum
from typing import Optional

from .buffer import MessageBuffer
from .connection import TCPConnectionManager
from .constants import (
    ACK_TIMEOUT,
    DEFAULT_PORT,
    HEARTBEAT_INTERVAL,
    MAX_RECONNECT_DELAY,
    MAX_RETRY_ATTEMPTS,
    RECEIVER_NULL,
    RECEIVER_SIA_DCS,
)
from .crc import CRCCalculator
from .message import SIAMessageBuilder, SIAMessageParser
from .reconnection import ReconnectionManager
from .sequence import SequenceCounter

logger = logging.getLogger(__name__)


class ClientState(Enum):
    """Client connection states."""

    DISCONNECTED = "disconnected"
    CONNECTING = "connecting"
    CONNECTED = "connected"
    RECONNECTING = "reconnecting"


class SIAClient:
    """SIA protocol client with automatic reconnection and buffering.

    Orchestrates all components to provide reliable SIA communication:
    - TCP connection management with automatic reconnection
    - Message buffering during disconnection
    - Automatic heartbeat every 10 minutes
    - ACK handling with retries
    - Sequence number management

    State Machine:
        DISCONNECTED → CONNECTING → CONNECTED
                    ↓                 ↓
                    ← RECONNECTING ←

    Messages are buffered in DISCONNECTED/CONNECTING/RECONNECTING states
    and flushed when entering CONNECTED state.

    Attributes:
        host: Target host address
        port: Target port number
        device_id: SIA device ID
        sequence_path: Path for sequence counter persistence
        buffer_path: Path for message buffer persistence
        _state: Current client state
        _connection: TCP connection manager
        _buffer: Message buffer
        _sequence: Sequence counter
        _reconnection: Reconnection manager
        _builder: Message builder
        _parser: Message parser
        _heartbeat_task: Background heartbeat task
        _connection_task: Background connection management task
        _running: Flag indicating if client is running
    """

    def __init__(
        self,
        host: str,
        port: int,
        device_id: int,
        sequence_path: str,
        buffer_path: str,
        max_reconnect_delay: float = MAX_RECONNECT_DELAY,
        heartbeat_interval: float = HEARTBEAT_INTERVAL,
        ack_timeout: float = ACK_TIMEOUT,
        fast_failover: bool = True,
    ) -> None:
        """Initialize SIA client.

        Args:
            host: Target host address (IP or hostname)
            port: Target port number (typically 10001)
            device_id: SIA device ID (e.g., 6652)
            sequence_path: Path for sequence counter persistence
            buffer_path: Path for message buffer persistence
            max_reconnect_delay: Maximum delay between reconnection attempts (default: 60s)
            heartbeat_interval: Interval between heartbeat messages (default: 600s / 10 minutes)
            ack_timeout: Timeout waiting for ACK in seconds (default: 10.0s)
            fast_failover: If True, reconnect immediately after ACK timeout (default: True)

        Examples:
            >>> client = SIAClient(
            ...     host='192.168.1.100',
            ...     port=10001,
            ...     device_id=6652,
            ...     sequence_path='/var/lib/sia_client/sequence.dat',
            ...     buffer_path='/var/lib/sia_client/buffer.json',
            ...     ack_timeout=5.0,  # Wait 5s for ACK
            ...     fast_failover=True  # Reconnect immediately on timeout
            ... )
            >>> await client.start()
        """
        if device_id <= 0 or device_id > 9999:
            raise ValueError(f"device_id must be between 1 and 9999, got {device_id}")

        self.host = host
        self.port = port
        self.device_id = device_id
        self.sequence_path = sequence_path
        self.buffer_path = buffer_path
        self.heartbeat_interval = heartbeat_interval
        self.ack_timeout = ack_timeout
        self.fast_failover = fast_failover

        # Track current server connection info
        self._current_server_host: Optional[str] = None
        self._current_server_port: Optional[int] = None

        # Initialize components
        self._state = ClientState.DISCONNECTED
        self._connection = TCPConnectionManager(host, port)
        self._buffer = MessageBuffer(buffer_path)
        self._sequence = SequenceCounter(sequence_path)
        self._reconnection = ReconnectionManager(max_attempts=0, max_delay=max_reconnect_delay)  # Infinite retries
        self._crc_calculator = CRCCalculator()
        self._builder = SIAMessageBuilder(device_id, self._crc_calculator)
        self._parser = SIAMessageParser(self._crc_calculator)

        # Background tasks
        self._heartbeat_task: Optional[asyncio.Task] = None
        self._connection_task: Optional[asyncio.Task] = None
        self._receive_task: Optional[asyncio.Task] = None
        self._running = False

        # ACK tracking for receive loop
        self._pending_acks: dict[int, asyncio.Event] = {}  # {sequence: Event to notify when ACK received}
        self._ack_lock = asyncio.Lock()  # Protect _pending_acks dict

        # EOF detection rate limiting (prevent log spam)
        self._eof_warning_count = 0  # Count consecutive EOF warnings
        self._last_eof_log_time = 0.0  # Timestamp of last EOF log

        # Event callback for incoming events
        self._event_callback = None

        # Note: Persisted data is loaded in start() to avoid blocking I/O in __init__

    async def start(self) -> None:
        """Start client and begin connection management.

        Starts background tasks:
        - Connection manager (connect + reconnect on failure)
        - Heartbeat loop (send NULL heartbeat every 10 minutes)

        Examples:
            >>> client = SIAClient('192.168.1.100', 10001, 6652, ':memory:', ':memory:')
            >>> await client.start()
            >>> # Client is now running with background tasks
        """
        if self._running:
            return

        self._running = True

        # Load persisted data
        await self._sequence.load()
        await self._buffer.load()

        # Start background tasks
        self._connection_task = asyncio.create_task(self._connection_manager())
        self._heartbeat_task = asyncio.create_task(self._heartbeat_loop())
        self._receive_task = asyncio.create_task(self._receive_loop())

        logger.info(f"SIA Client started for device {self.device_id}")

    async def stop(self) -> None:
        """Stop client gracefully.

        Cancels background tasks, disconnects, and saves state.

        Examples:
            >>> await client.start()
            >>> # ... do work ...
            >>> await client.stop()
        """
        if not self._running:
            return

        self._running = False

        # Cancel background tasks
        if self._heartbeat_task:
            self._heartbeat_task.cancel()
            try:
                await self._heartbeat_task
            except asyncio.CancelledError:
                pass

        if self._connection_task:
            self._connection_task.cancel()
            try:
                await self._connection_task
            except asyncio.CancelledError:
                pass

        if self._receive_task:
            self._receive_task.cancel()
            try:
                await self._receive_task
            except asyncio.CancelledError:
                pass

        # Disconnect
        await self._connection.disconnect()
        self._state = ClientState.DISCONNECTED

        # Save state
        await self._sequence.save(self._sequence.current)
        await self._buffer.save()

        logger.info("SIA Client stopped")

    async def send_event(
        self, event_code: str, zone: Optional[int] = None
    ) -> bool:
        """Send event message with automatic retry.

        If connected, sends immediately. If disconnected, buffers for later.
        Retries up to MAX_RETRY_ATTEMPTS times if ACK not received.

        Args:
            event_code: SIA event code (e.g., 'NCL', 'NOP', 'NBA1')
            zone: Zone number for zoned events (e.g., 1, 2). None for system events.

        Returns:
            True if sent and ACKed (or buffered), False if failed after retries

        Examples:
            >>> await client.start()
            >>> success = await client.send_event('NCL')  # Close alarm
            >>> success = await client.send_event('NBA1', zone=1)  # Burglary alarm zone 1
        """
        # Get next sequence number
        sequence = self._sequence.get_next()

        # Build message (build_event doesn't take receiver, it's always SIA-DCS)
        message = self._builder.build_event(
            event_code=event_code,
            sequence=sequence,
            zone=zone,
        )

        # If not connected, buffer the message
        if self._state != ClientState.CONNECTED:
            self._buffer.add(message, sequence, event_code, zone)
            await self._buffer.save()
            logger.debug(
                f"Buffered event {event_code} seq={sequence} (state={self._state.value})"
            )
            return True

        # Try to send with retries
        for attempt in range(MAX_RETRY_ATTEMPTS):
            try:
                # Send message
                await self._connection.send(message)
                logger.debug(
                    f"Sent event {event_code} seq={sequence} attempt={attempt + 1}"
                )

                # Wait for ACK using Event-based notification from receive loop
                ack_received = await self._wait_for_ack_event(
                    sequence, timeout=self.ack_timeout
                )

                if ack_received:
                    logger.debug(f"ACK received for seq={sequence}")
                    # Call event callback if registered
                    if self._event_callback:
                        try:
                            self._event_callback(event_code, zone)
                        except Exception as e:
                            logger.error(f"Error in event callback: {e}")
                    return True
                else:
                    logger.warning(
                        f"ACK timeout for seq={sequence} attempt={attempt + 1}"
                    )

            except (ConnectionError, TimeoutError) as e:
                logger.warning(
                    f"Send failed for seq={sequence} attempt={attempt + 1}: {e}"
                )
                # Connection lost - clean up TCP connection
                await self._connection.disconnect()
                self._current_server_host = None  # Clear current server
                self._current_server_port = None
                self._state = ClientState.DISCONNECTED
                break

        # Failed after retries, buffer for later
        self._buffer.add(message, sequence, event_code, zone)
        await self._buffer.save()
        logger.error(
            f"Failed to send event {event_code} seq={sequence}, buffered. Connection lost."
        )
        # Multiple ACK timeouts indicate dead connection - clean up TCP connection
        await self._connection.disconnect()
        self._current_server_host = None  # Clear current server
        self._current_server_port = None
        self._state = ClientState.DISCONNECTED

        # Delay is constant, no need to reset
        if self.fast_failover:
            logger.info("Fast failover enabled: will reconnect to backup")

        return False

    async def send_heartbeat(self) -> None:
        """Send NULL heartbeat message.

        Heartbeats use sequence 0000 and receiver "NULL".

        Examples:
            >>> await client.start()
            >>> await client.send_heartbeat()
        """
        sequence = self._sequence.get_heartbeat_sequence()
        message = self._builder.build_heartbeat_null()

        # Allow heartbeat during CONNECTING state (for initial connection validation)
        if self._state not in (ClientState.CONNECTED, ClientState.CONNECTING):
            logger.debug(f"Not in valid state for heartbeat (state={self._state.value}), skipping")
            return

        try:
            await self._connection.send(message)
            logger.debug("Heartbeat sent")

            # Wait for ACK using Event-based notification from receive loop
            ack_received = await self._wait_for_ack_event(
                sequence, timeout=self.ack_timeout
            )

            if not ack_received:
                logger.warning("Heartbeat ACK timeout - connection may be dead")

                # ACK timeout is ALWAYS a failure (both standard and fast mode)
                await self._connection.disconnect()
                self._current_server_host = None
                self._current_server_port = None

                if self._state == ClientState.CONNECTING:
                    # Initial connection - just mark as DISCONNECTED
                    logger.error("Initial heartbeat ACK timeout - connection failed")
                    self._state = ClientState.DISCONNECTED
                else:
                    # We were CONNECTED - ACK timeout triggers failover
                    logger.warning("Heartbeat ACK timeout - triggering failover")
                    self._state = ClientState.DISCONNECTED

                    # Delay is constant for all modes

        except (ConnectionError, TimeoutError) as e:
            logger.warning(f"Heartbeat send failed: {e}")

            # Clean up TCP connection immediately
            await self._connection.disconnect()
            self._current_server_host = None  # Clear current server
            self._current_server_port = None

            # If we're in CONNECTING state, this is initial connection failure
            if self._state == ClientState.CONNECTING:
                logger.error("Initial heartbeat send failed - connection failed")
                self._state = ClientState.DISCONNECTED
            else:
                # We were CONNECTED, now lost connection
                logger.warning("Lost connection, triggering reconnection")
                self._state = ClientState.DISCONNECTED

            # Delay is constant for all modes

    def register_event_callback(self, callback) -> None:
        """Register callback for incoming SIA events.

        The callback will be called when events are received from the SIA server.

        Args:
            callback: Callable with signature (event_code: str, zone: Optional[int]) -> None

        Examples:
            >>> def on_event(event_code, zone):
            ...     print(f"Received event: {event_code}, zone: {zone}")
            >>> client.register_event_callback(on_event)
        """
        self._event_callback = callback

    async def _wait_for_ack_event(self, sequence: int, timeout: float) -> bool:
        """Wait for ACK using Event-based notification from receive loop.

        This method registers an Event in _pending_acks, which will be set
        by the _receive_loop() when the ACK arrives.

        Args:
            sequence: Expected sequence number in ACK
            timeout: Wait timeout in seconds

        Returns:
            True if ACK received, False if timeout

        Internal method used by send_heartbeat() and send_event().
        """
        # Create an Event for this sequence
        event = asyncio.Event()

        # Register it in pending_acks
        async with self._ack_lock:
            self._pending_acks[sequence] = event

        try:
            # Wait for the Event to be set (with timeout)
            await asyncio.wait_for(event.wait(), timeout=timeout)
            return True
        except asyncio.TimeoutError:
            return False
        finally:
            # Clean up the Event from pending_acks
            async with self._ack_lock:
                self._pending_acks.pop(sequence, None)

    async def _heartbeat_loop(self) -> None:
        """Background task: Send heartbeat every configured interval.

        Internal method running as background task.
        """
        while self._running:
            try:
                await asyncio.sleep(self.heartbeat_interval)

                if self._state == ClientState.CONNECTED:
                    await self.send_heartbeat()

            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Error in heartbeat loop: {e}")

    async def _receive_loop(self) -> None:
        """Background task: Continuously read from socket to detect disconnections and receive ACKs.

        This loop:
        - Reads data from socket continuously
        - Detects EOF (socket closure) immediately -> triggers disconnect
        - Parses incoming SIA messages
        - Notifies waiting tasks when ACKs arrive (via Events in _pending_acks)
        - Processes incoming events (calls event callback)

        Internal method running as background task.
        """
        from .message import SIAMessageParser
        from .crc import CRCCalculator

        crc_calculator = CRCCalculator()
        parser = SIAMessageParser(crc_calculator)
        buffer = b""  # Buffer for incomplete messages

        while self._running:
            try:
                # Only read when we have a TCP connection
                if not self._connection.is_connected():
                    await asyncio.sleep(0.5)
                    continue

                # Read from socket with short timeout to allow periodic checks
                try:
                    data = await asyncio.wait_for(
                        self._connection._reader.read(1024),
                        timeout=1.0
                    )
                except asyncio.TimeoutError:
                    # No data received, loop again
                    continue

                # EOF detected - socket closed by remote
                if not data:
                    # Rate limit EOF warnings to prevent log spam (max 1 log per 5 seconds)
                    import time
                    current_time = time.time()
                    if current_time - self._last_eof_log_time >= 5.0:
                        logger.warning(
                            f"Socket closed (EOF detected) - "
                            f"suppressed {self._eof_warning_count} similar warnings"
                        )
                        self._last_eof_log_time = current_time
                        self._eof_warning_count = 0
                    else:
                        self._eof_warning_count += 1

                    # Mode handling: EOF triggers failover ONLY in fast mode
                    if self._state == ClientState.CONNECTED:
                        if self.fast_failover:
                            # FAST MODE: EOF triggers failover
                            logger.info("Fast failover: EOF detected, triggering failover")
                            self._state = ClientState.DISCONNECTED
                            await self._connection.disconnect()
                            self._current_server_host = None
                            self._current_server_port = None
                            # Delay is constant, no need to reset
                        else:
                            # STANDARD MODE: EOF does NOT trigger failover
                            # Just log and cleanup, wait for ACK timeout
                            logger.debug("Standard mode: EOF detected, waiting for ACK timeout")
                            await self._connection.disconnect()
                            # State stays CONNECTED - will timeout on next heartbeat ACK

                    # Wait before checking again to avoid DOS
                    await asyncio.sleep(0.5)
                    continue

                # Add received data to buffer
                buffer += data

                # Try to extract complete messages from buffer
                # SIA messages are delimited by LF (0x0A) at start and CR (0x0D) at end
                while b'\n' in buffer and b'\r' in buffer:
                    # Find first LF
                    lf_index = buffer.index(b'\n')

                    # Discard any data before the first LF (garbage or partial data)
                    if lf_index > 0:
                        logger.debug("Receive loop: Discarding %d bytes before LF", lf_index)
                        buffer = buffer[lf_index:]
                        lf_index = 0

                    # Look for CR after LF
                    cr_index = buffer.find(b'\r', lf_index)

                    if cr_index == -1:
                        # No complete message yet, wait for more data
                        break

                    # Extract complete message (including LF and CR)
                    message_data = buffer[lf_index:cr_index + 1]

                    # Remove message from buffer
                    buffer = buffer[cr_index + 1:]

                    # Verify message format before parsing
                    if len(message_data) < 3 or message_data[0] != 0x0A or message_data[-1] != 0x0D:
                        logger.debug("Receive loop: Invalid message format, skipping")
                        continue

                    # Try to parse the message
                    try:
                        message = parser.parse(message_data)

                        # Check if this is an ACK
                        if message.receiver == "ACK":
                            # Extract sequence from ACK message
                            # ACK format: <CRC><Length>"ACK"<Sequence>L0#<Device>[]
                            ack_sequence = message.sequence
                            logger.debug(f"Receive loop: Received ACK for sequence {ack_sequence}")

                            # Notify any task waiting for this ACK
                            async with self._ack_lock:
                                if ack_sequence in self._pending_acks:
                                    event = self._pending_acks[ack_sequence]
                                    event.set()  # Wake up the waiting task
                                    logger.debug(f"Notified waiting task for ACK sequence {ack_sequence}")

                        else:
                            # Non-ACK message - could be an event from server
                            logger.debug(f"Receive loop: Received non-ACK message: {message.receiver}")

                            # Call event callback if registered
                            if self._event_callback:
                                try:
                                    # Extract event code and zone from message if present
                                    # Event format in brackets: [#<Device>|<EventCode><Zone>]
                                    # For now, just log - full event parsing can be added later
                                    logger.debug(f"Event received: {message}")
                                except Exception as e:
                                    logger.error(f"Error in event callback: {e}")

                    except Exception as e:
                        # Not a valid SIA message or wrong format
                        logger.debug(f"Receive loop: Failed to parse message: {e}")
                        continue

            except asyncio.CancelledError:
                logger.debug("Receive loop cancelled")
                break
            except Exception as e:
                logger.error(f"Error in receive loop: {e}", exc_info=True)
                await asyncio.sleep(0.5)

    async def _connection_manager(self) -> None:
        """Background task: Manage connection with automatic reconnection.

        Clean state machine:
        - DISCONNECTED: No connection
        - CONNECTING: Attempting TCP + waiting for first ACK
        - CONNECTED: Fully operational (ACK received)
        - RECONNECTING: Waiting with backoff before retry

        Transitions:
        - DISCONNECTED → CONNECTING (attempt_count == 0) or RECONNECTING (attempt_count > 0)
        - CONNECTING → CONNECTED (ACK received) or DISCONNECTED (failure)
        - CONNECTED → DISCONNECTED (ACK timeout OR fast_failover EOF)
        - RECONNECTING → CONNECTING (after backoff delay)
        """
        while self._running:
            try:
                # ============================================================
                # STATE: DISCONNECTED
                # ============================================================
                if self._state == ClientState.DISCONNECTED:
                    if self._reconnection.get_attempt_count() == 0:
                        # First connection attempt - go directly to CONNECTING
                        await self._transition_to_connecting()
                    else:
                        # Failed before - go to RECONNECTING with backoff
                        self._state = ClientState.RECONNECTING
                        logger.debug("Moving to RECONNECTING state")

                # ============================================================
                # STATE: RECONNECTING
                # ============================================================
                elif self._state == ClientState.RECONNECTING:
                    if not self._reconnection.should_reconnect():
                        logger.error("Max reconnection attempts reached")
                        self._running = False
                        break

                    delay = self._reconnection.get_delay()
                    logger.info(f"Reconnecting in {delay}s (attempt {self._reconnection.get_attempt_count() + 1})")
                    await asyncio.sleep(delay)

                    # Increment attempt before trying
                    self._reconnection.increment()

                    # Try to connect
                    await self._transition_to_connecting()

                # ============================================================
                # STATE: CONNECTING
                # ============================================================
                elif self._state == ClientState.CONNECTING:
                    # Wait for heartbeat result (handled in _try_connect)
                    # If successful, _try_connect sets state to CONNECTED
                    # If failed, _try_connect sets state to DISCONNECTED
                    await asyncio.sleep(0.1)

                # ============================================================
                # STATE: CONNECTED
                # ============================================================
                elif self._state == ClientState.CONNECTED:
                    # Just monitor - state changes handled by send_heartbeat() and _receive_loop()
                    await asyncio.sleep(1)

                else:
                    # Unknown state
                    logger.error(f"Unknown state: {self._state}")
                    await asyncio.sleep(1)

            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Error in connection manager: {e}", exc_info=True)
                await asyncio.sleep(1)

    async def _transition_to_connecting(self) -> None:
        """Transition to CONNECTING state and attempt connection.

        Sets state to CONNECTED if successful, DISCONNECTED if failed.
        """
        self._state = ClientState.CONNECTING
        logger.info("Connecting to SIA receiver...")

        try:
            # TCP connect
            await self._connection.connect()
            self._current_server_host = self.host
            self._current_server_port = self.port
            logger.info(f"TCP connected to {self.host}:{self.port}, waiting for ACK...")

            # Send heartbeat and wait for ACK
            await self.send_heartbeat()

            # Check result
            if self._state == ClientState.CONNECTING:
                # Success - heartbeat was ACKed
                self._state = ClientState.CONNECTED
                self._reconnection.reset()  # Reset attempt counter
                logger.info(f"Connected to {self.host}:{self.port} (ACK received)")
                await self._flush_buffer()

            elif self._state == ClientState.DISCONNECTED:
                # Failed - heartbeat timeout or error
                # Increment attempt counter (if not already done)
                if self._reconnection.get_attempt_count() == 0:
                    self._reconnection.increment()
                logger.debug("Connection attempt failed (no ACK)")

        except (ConnectionError, TimeoutError, OSError) as e:
            logger.error(f"Connection failed: {e}")
            await self._connection.disconnect()
            self._current_server_host = None
            self._current_server_port = None
            self._state = ClientState.DISCONNECTED
            # Increment attempt counter
            if self._reconnection.get_attempt_count() == 0:
                self._reconnection.increment()

    async def _flush_buffer(self) -> None:
        """Send all buffered messages after reconnection.

        Internal method called when entering CONNECTED state.
        """
        if self._buffer.is_empty():
            return

        logger.info(f"Flushing {self._buffer.size()} buffered messages")

        while not self._buffer.is_empty():
            next_msg = self._buffer.get_next()
            if next_msg is None:
                break

            message_bytes, sequence, event_code, zone = next_msg

            try:
                # Send buffered message
                await self._connection.send(message_bytes)
                logger.debug(f"Sent buffered message seq={sequence} event={event_code}")

                # Wait for ACK using Event-based notification from receive loop
                ack_received = await self._wait_for_ack_event(
                    sequence, timeout=self.ack_timeout
                )

                if ack_received:
                    # Remove from buffer
                    self._buffer.mark_acked(sequence)
                    await self._buffer.save()
                    logger.debug(f"Buffered message seq={sequence} ACKed")

                    # Call event callback if registered and we have event info
                    if self._event_callback and event_code:
                        try:
                            logger.debug(f"Calling callback for buffered event {event_code}")
                            self._event_callback(event_code, zone)
                        except Exception as e:
                            logger.error(f"Error in event callback for buffered message: {e}")
                else:
                    # ACK timeout, stop flushing and retry later
                    logger.warning(f"ACK timeout for buffered seq={sequence}, stopping flush")
                    break

            except (ConnectionError, TimeoutError) as e:
                logger.warning(f"Error flushing buffered seq={sequence}: {e}")
                # Connection lost, will be handled by connection_manager
                break

    def get_state(self) -> ClientState:
        """Get current client state.

        Returns:
            Current ClientState

        Examples:
            >>> client = SIAClient('192.168.1.100', 10001, 6652, ':memory:', ':memory:')
            >>> client.get_state()
            <ClientState.DISCONNECTED: 'disconnected'>
        """
        return self._state

    def get_buffered_count(self) -> int:
        """Get number of buffered messages.

        Returns:
            Number of messages waiting in buffer

        Examples:
            >>> client = SIAClient('192.168.1.100', 10001, 6652, ':memory:', ':memory:')
            >>> client.get_buffered_count()
            0
        """
        return self._buffer.size()

    def get_current_server(self) -> Optional[str]:
        """Get current server connection information.

        Returns a string describing the current server state:
        - None: No TCP connection to any server
        - "host:port (TCP only)": TCP connected but no ACK received yet
        - "host:port": Fully connected (TCP + ACK confirmed)

        Returns:
            Server info string, or None if not connected

        Examples:
            >>> client = SIAClient('192.168.1.100', 10001, 6652, ':memory:', ':memory:')
            >>> client.get_current_server()
            None
            >>> # After TCP connect but before ACK:
            >>> client.get_current_server()
            '192.168.1.100:10001 (TCP only)'
            >>> # After ACK confirmed:
            >>> client.get_current_server()
            '192.168.1.100:10001'
        """
        if self._current_server_host is None or self._current_server_port is None:
            return None

        server_str = f"{self._current_server_host}:{self._current_server_port}"

        # If state is CONNECTING, we have TCP but no ACK yet
        if self._state == ClientState.CONNECTING:
            return f"{server_str} (TCP only)"

        # If state is CONNECTED, we have TCP + ACK confirmed
        if self._state == ClientState.CONNECTED:
            return server_str

        # Otherwise (DISCONNECTED, RECONNECTING), should not have server set
        # but return it anyway with indication
        return None

"""TCP connection manager for SIA protocol.

Manages TCP connections with asyncio, timeout handling, and ACK waiting.
Based on SPECIFICATION_PROTOCOLE_SIA_SOMFY.md v1.7 Section 8 (Connection Management).
"""

import asyncio
import logging
import socket
from typing import Optional

from .constants import DEFAULT_TIMEOUT, ACK_TIMEOUT
from .crc import CRCCalculator
from .message import SIAMessageParser

logger = logging.getLogger(__name__)


class TCPConnectionManager:
    """Manage TCP connections with asyncio streams.

    Provides async TCP connection management with:
    - Connection timeout handling
    - Automatic socket cleanup on errors
    - Thread-safe state management
    - ACK waiting with timeout
    - Send/receive with error handling

    Attributes:
        host: Target host address
        port: Target port number
        timeout: Connection/operation timeout in seconds
        _reader: AsyncIO StreamReader (None when disconnected)
        _writer: AsyncIO StreamWriter (None when disconnected)
        _connected: Connection state flag
        _lock: Asyncio lock for thread safety
    """

    def __init__(self, host: str, port: int, timeout: float = DEFAULT_TIMEOUT) -> None:
        """Initialize TCP connection manager.

        Args:
            host: Target host address (IP or hostname)
            port: Target port number
            timeout: Connection timeout in seconds. Default: 5.0

        Examples:
            >>> manager = TCPConnectionManager('192.168.1.100', 10001)
            >>> await manager.connect()
        """
        if port <= 0 or port > 65535:
            raise ValueError(f"Port must be between 1 and 65535, got {port}")
        if timeout <= 0:
            raise ValueError(f"Timeout must be > 0, got {timeout}")

        self.host = host
        self.port = port
        self.timeout = timeout

        self._reader: Optional[asyncio.StreamReader] = None
        self._writer: Optional[asyncio.StreamWriter] = None
        self._connected = False
        self._lock = asyncio.Lock()  # For connection and send operations
        self._read_lock = asyncio.Lock()  # For read operations to prevent concurrent reads

    async def connect(self) -> None:
        """Establish TCP connection to host:port.

        Raises:
            ConnectionError: If connection fails
            TimeoutError: If connection times out
            OSError: On network errors

        Examples:
            >>> manager = TCPConnectionManager('192.168.1.100', 10001)
            >>> await manager.connect()
            >>> manager.is_connected()
            True
        """
        async with self._lock:
            if self._connected:
                # Already connected
                return

            try:
                # Establish connection with timeout
                self._reader, self._writer = await asyncio.wait_for(
                    asyncio.open_connection(self.host, self.port),
                    timeout=self.timeout,
                )

                # Enable TCP keepalive for fast disconnect detection
                self._enable_tcp_keepalive()

                self._connected = True

            except asyncio.TimeoutError as e:
                self._cleanup()
                raise TimeoutError(
                    f"Connection to {self.host}:{self.port} timed out after {self.timeout}s"
                ) from e

            except OSError as e:
                self._cleanup()
                raise ConnectionError(
                    f"Failed to connect to {self.host}:{self.port}: {e}"
                ) from e

    async def disconnect(self) -> None:
        """Close connection gracefully.

        Examples:
            >>> manager = TCPConnectionManager('192.168.1.100', 10001)
            >>> await manager.connect()
            >>> await manager.disconnect()
            >>> manager.is_connected()
            False
        """
        async with self._lock:
            if not self._connected:
                # Already disconnected
                return

            try:
                if self._writer:
                    self._writer.close()
                    await self._writer.wait_closed()

            except Exception as e:
                # Log but don't raise on disconnect errors
                print(f"Warning: Error during disconnect: {e}")

            finally:
                self._cleanup()

    async def send(self, data: bytes) -> None:
        """Send data over connection.

        Args:
            data: Bytes to send

        Raises:
            ConnectionError: If not connected or send fails

        Examples:
            >>> manager = TCPConnectionManager('192.168.1.100', 10001)
            >>> await manager.connect()
            >>> await manager.send(b'test message')
        """
        async with self._lock:
            if not self._connected or not self._writer:
                raise ConnectionError("Not connected")

            try:
                self._writer.write(data)
                await self._writer.drain()

            except (OSError, ConnectionError, BrokenPipeError) as e:
                self._cleanup()
                raise ConnectionError(f"Failed to send data: {e}") from e

    async def receive(self, max_size: int = 1024) -> bytes:
        """Receive data from connection.

        Args:
            max_size: Maximum bytes to receive. Default: 1024

        Returns:
            Received bytes (may be empty if connection closed)

        Raises:
            ConnectionError: If not connected
            TimeoutError: If receive times out

        Examples:
            >>> manager = TCPConnectionManager('192.168.1.100', 10001)
            >>> await manager.connect()
            >>> data = await manager.receive()
        """
        if not self._connected or not self._reader:
            raise ConnectionError("Not connected")

        try:
            # Read with timeout
            data = await asyncio.wait_for(
                self._reader.read(max_size), timeout=self.timeout
            )

            # Empty data means connection closed
            if not data:
                self._cleanup()
                raise ConnectionError("Connection closed by remote host")

            return data

        except asyncio.TimeoutError as e:
            raise TimeoutError(f"Receive timed out after {self.timeout}s") from e

        except (OSError, ConnectionError) as e:
            self._cleanup()
            raise ConnectionError(f"Failed to receive data: {e}") from e

    def is_connected(self) -> bool:
        """Check if currently connected.

        Returns:
            True if connected, False otherwise

        Examples:
            >>> manager = TCPConnectionManager('192.168.1.100', 10001)
            >>> manager.is_connected()
            False
            >>> await manager.connect()
            >>> manager.is_connected()
            True
        """
        return self._connected

    async def wait_for_ack(
        self, sequence: int, timeout: float = ACK_TIMEOUT
    ) -> bool:
        """Wait for ACK message with specific sequence number.

        Reads messages until ACK with matching sequence is received or timeout.

        Args:
            sequence: Expected sequence number in ACK
            timeout: Wait timeout in seconds. Default: 10.0

        Returns:
            True if ACK received, False if timeout

        Examples:
            >>> manager = TCPConnectionManager('192.168.1.100', 10001)
            >>> await manager.connect()
            >>> await manager.send(b'some message')
            >>> ack_received = await manager.wait_for_ack(1)
        """
        if not self._connected or not self._reader:
            raise ConnectionError("Not connected")

        # Acquire read lock to prevent concurrent reads from the same stream
        async with self._read_lock:
            crc_calculator = CRCCalculator()
            parser = SIAMessageParser(crc_calculator)
            start_time = asyncio.get_event_loop().time()
            buffer = b""  # Buffer for incomplete messages

            try:
                while True:
                    # Check timeout
                    elapsed = asyncio.get_event_loop().time() - start_time
                    if elapsed >= timeout:
                        return False

                    remaining_timeout = timeout - elapsed

                    try:
                        # Read data with remaining timeout
                        data = await asyncio.wait_for(
                            self._reader.read(1024), timeout=remaining_timeout
                        )

                        if not data:
                            # Connection closed
                            self._cleanup()
                            raise ConnectionError("Connection closed while waiting for ACK")

                        # Add to buffer
                        buffer += data

                        # Try to extract complete messages from buffer
                        # SIA messages are delimited by LF (0x0A) at start and CR (0x0D) at end
                        while b'\n' in buffer and b'\r' in buffer:
                            # Find first LF
                            lf_index = buffer.index(b'\n')

                            # Discard any data before the first LF (garbage or partial data)
                            if lf_index > 0:
                                logger.debug("Discarding %d bytes before LF: %r", lf_index, buffer[:lf_index])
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
                                logger.debug("Invalid message format, skipping: %r", message_data[:50])
                                continue

                            # Try to parse the message
                            try:
                                message = parser.parse(message_data)

                                # Check if this is an ACK for our sequence
                                if message.receiver == "ACK":
                                    # Extract sequence from ACK message
                                    # ACK format: <CRC><Length>"ACK"<Sequence>L0#<Device>[]
                                    if message.sequence == sequence:
                                        return True

                            except Exception as e:
                                # Not a valid SIA message or wrong format, continue waiting
                                # This includes MalformedMessageError, InvalidCRCError, ValueError, KeyError
                                logger.debug(
                                    "Received data that couldn't be parsed as SIA message: %s (data: %r)",
                                    e,
                                    message_data[:50] if len(message_data) > 50 else message_data
                                )
                                continue

                    except asyncio.TimeoutError:
                        # Timeout while waiting
                        return False

            except (OSError, ConnectionError) as e:
                self._cleanup()
                raise ConnectionError(f"Error while waiting for ACK: {e}") from e

    def _cleanup(self) -> None:
        """Clean up connection resources.

        Internal method to reset connection state.
        """
        self._connected = False
        self._reader = None
        self._writer = None

    def _enable_tcp_keepalive(self) -> None:
        """Enable TCP keepalive on the socket for fast disconnect detection.

        Configures aggressive TCP keepalive settings:
        - Start probing after 1 second of idle time (macOS)
        - Send probes every 1 second
        - Close connection after 3 failed probes (total ~4 seconds to detect)

        This ensures disconnections are detected within ~5 seconds instead of
        the default TCP timeout which can be 30+ seconds.
        """
        if not self._writer:
            return

        try:
            sock = self._writer.get_extra_info('socket')
            if sock is None:
                logger.warning("Cannot enable TCP keepalive: socket is None")
                return

            # Enable TCP keepalive
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)

            # Platform-specific keepalive configuration
            import sys
            if sys.platform == 'darwin':  # macOS
                # macOS uses TCP_KEEPALIVE but it may not be available in older Python
                # Use more aggressive settings: start after 1s, probe every 1s, 3 probes = 4s total
                try:
                    # TCP_KEEPALIVE: time in seconds before starting keepalive probes
                    sock.setsockopt(socket.IPPROTO_TCP, 0x10, 1)  # TCP_KEEPALIVE = 0x10, start after 1s
                except (OSError, AttributeError):
                    pass
                # Set interval and count
                try:
                    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPINTVL, 1)  # Probe every 1s
                    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPCNT, 3)  # 3 probes
                except (OSError, AttributeError):
                    pass
            elif sys.platform.startswith('linux'):  # Linux / Debian
                # Use aggressive settings for fast disconnect detection: 1+1+1 = ~4s total
                # TCP_KEEPIDLE: time in seconds before starting keepalive probes
                sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPIDLE, 1)  # Start after 1s
                # TCP_KEEPINTVL: time in seconds between keepalive probes
                sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPINTVL, 1)  # Probe every 1s
                # TCP_KEEPCNT: number of keepalive probes before declaring connection dead
                sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPCNT, 3)  # 3 probes
            elif sys.platform == 'win32':  # Windows
                # Windows uses different approach with TCP_KEEPIDLE
                sock.ioctl(socket.SIO_KEEPALIVE_VALS, (1, 5000, 3000))

            logger.debug(f"TCP keepalive enabled on {self.host}:{self.port}")

        except Exception as e:
            # Non-critical error, log and continue
            logger.warning(f"Failed to enable TCP keepalive: {e}")

    async def __aenter__(self):
        """Async context manager entry.

        Examples:
            >>> async with TCPConnectionManager('192.168.1.100', 10001) as conn:
            ...     await conn.send(b'message')
        """
        await self.connect()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        """Async context manager exit."""
        await self.disconnect()
        return False

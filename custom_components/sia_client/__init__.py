"""SIA Client integration for Home Assistant."""

import asyncio
import logging
from datetime import datetime
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
import voluptuous as vol

from .core.client import SIAClient

from .const import (
    CONF_ACK_TIMEOUT,
    CONF_BACKUP_HOST,
    CONF_BACKUP_PORT,
    CONF_DEVICE_ID,
    CONF_FAILBACK_CHECK_INTERVAL,
    CONF_FAST_FAILOVER,
    CONF_HEARTBEAT_INTERVAL,
    CONF_HOST,
    CONF_MAX_FAILURES_BEFORE_FAILOVER,
    CONF_MONITOR_INTERVAL,
    CONF_PORT,
    CONF_RECONNECT_DELAY,
    DEFAULT_ACK_TIMEOUT,
    DEFAULT_FAILBACK_CHECK_INTERVAL,
    DEFAULT_FAST_FAILOVER,
    DEFAULT_HEARTBEAT_INTERVAL,
    DEFAULT_MAX_FAILURES_BEFORE_FAILOVER,
    DEFAULT_MONITOR_INTERVAL,
    DEFAULT_RECONNECT_DELAY,
    DOMAIN,
    EVENT_TYPE_PREFIX,
    SERVICE_SEND_EVENT,
)

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [Platform.ALARM_CONTROL_PANEL, Platform.SENSOR, Platform.BINARY_SENSOR]


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    """Set up the SIA Client component."""
    hass.data.setdefault(DOMAIN, {})
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up SIA Client from a config entry."""
    _LOGGER.debug("Setting up SIA Client entry: %s", entry.entry_id)

    # Create coordinator
    coordinator = SIAClientCoordinator(hass, entry)

    # Store coordinator
    hass.data.setdefault(DOMAIN, {})
    hass.data[DOMAIN][entry.entry_id] = coordinator

    # Start the SIA client
    try:
        await coordinator.async_start()
    except Exception as err:
        _LOGGER.error("Failed to start SIA client: %s", err)
        return False

    # Forward setup to platforms
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    # Register services
    await _async_register_services(hass, coordinator)

    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    _LOGGER.debug("Unloading SIA Client entry: %s", entry.entry_id)

    # Unload platforms
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)

    if unload_ok:
        # Stop coordinator
        coordinator = hass.data[DOMAIN][entry.entry_id]
        await coordinator.async_stop()

        # Remove coordinator
        hass.data[DOMAIN].pop(entry.entry_id)

    return unload_ok


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Remove a config entry."""
    _LOGGER.debug("Removing SIA Client entry: %s", entry.entry_id)

    # Clean up any persistent data files
    sequence_path = hass.config.path(f"sia_client_{entry.entry_id}_sequence.json")
    buffer_path = hass.config.path(f"sia_client_{entry.entry_id}_buffer.json")

    import os

    for path in [sequence_path, buffer_path]:
        if os.path.exists(path):
            try:
                os.remove(path)
                _LOGGER.debug("Removed file: %s", path)
            except Exception as err:
                _LOGGER.warning("Failed to remove file %s: %s", path, err)


async def _async_register_services(
    hass: HomeAssistant, coordinator: "SIAClientCoordinator"
) -> None:
    """Register services for SIA Client."""

    async def async_send_event(call: ServiceCall) -> None:
        """Handle send_event service call."""
        event_code = call.data["event_code"]
        zone = call.data.get("zone")

        _LOGGER.debug("Service call: send_event(event_code=%s, zone=%s)", event_code, zone)

        try:
            await coordinator.async_send_event(event_code, zone)
        except Exception as err:
            _LOGGER.error("Failed to send event: %s", err)
            raise

    # Register service only if not already registered
    if not hass.services.has_service(DOMAIN, SERVICE_SEND_EVENT):
        hass.services.async_register(
            DOMAIN,
            SERVICE_SEND_EVENT,
            async_send_event,
            schema=vol.Schema({
                vol.Required("event_code"): str,
                vol.Optional("zone"): int,
            }),
        )


class SIAClientCoordinator(DataUpdateCoordinator):
    """Coordinator to manage SIA Client lifecycle and events."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=None,  # Push-based, no polling
        )

        self.entry = entry
        self.client: SIAClient | None = None
        self._connection_state = "disconnected"
        self._last_event: dict[str, Any] | None = None

        # Store primary and backup server configuration
        self._primary_host = entry.data[CONF_HOST]
        self._primary_port = entry.data[CONF_PORT]

        # Normalize backup settings (treat empty strings as None)
        backup_host = entry.data.get(CONF_BACKUP_HOST)
        backup_port = entry.data.get(CONF_BACKUP_PORT)
        self._backup_host = backup_host if backup_host and backup_host.strip() else None
        self._backup_port = backup_port if backup_port else None

        self._current_server = "primary"  # Track which server is in use

        # Debug log configuration
        _LOGGER.info(
            "SIA Client configuration: primary=%s:%s, backup=%s:%s, max_failures=%d",
            self._primary_host,
            self._primary_port,
            self._backup_host if self._backup_host else "NOT CONFIGURED",
            self._backup_port if self._backup_port else "N/A",
            entry.options.get(CONF_MAX_FAILURES_BEFORE_FAILOVER, DEFAULT_MAX_FAILURES_BEFORE_FAILOVER),
        )

        # Paths for persistence
        self._sequence_path = hass.config.path(f"sia_client_{entry.entry_id}_sequence.json")
        self._buffer_path = hass.config.path(f"sia_client_{entry.entry_id}_buffer.json")

        # Failover tracking
        self._connection_failures = 0
        # Get max_failures from options or use default
        self._max_failures_before_failover = entry.options.get(
            CONF_MAX_FAILURES_BEFORE_FAILOVER, DEFAULT_MAX_FAILURES_BEFORE_FAILOVER
        )
        # Get failback check interval from options (in seconds)
        self._failback_check_interval = entry.options.get(
            CONF_FAILBACK_CHECK_INTERVAL, DEFAULT_FAILBACK_CHECK_INTERVAL
        )
        self._monitor_task: asyncio.Task | None = None
        self._failback_check_counter = 0  # Counter to check primary availability

        # Create SIA client with primary server
        self._create_client(self._primary_host, self._primary_port)

    def _create_client(self, host: str, port: int) -> None:
        """Create SIA client with specified server."""
        # Get options from config or use defaults
        reconnect_delay = self.entry.options.get(CONF_RECONNECT_DELAY, DEFAULT_RECONNECT_DELAY)
        heartbeat_interval = self.entry.options.get(CONF_HEARTBEAT_INTERVAL, DEFAULT_HEARTBEAT_INTERVAL)
        ack_timeout = self.entry.options.get(CONF_ACK_TIMEOUT, DEFAULT_ACK_TIMEOUT)
        fast_failover = self.entry.options.get(CONF_FAST_FAILOVER, DEFAULT_FAST_FAILOVER)

        self.client = SIAClient(
            host=host,
            port=port,
            device_id=self.entry.data[CONF_DEVICE_ID],
            sequence_path=self._sequence_path,
            buffer_path=self._buffer_path,
            max_reconnect_delay=float(reconnect_delay),
            heartbeat_interval=float(heartbeat_interval),
            ack_timeout=float(ack_timeout),
            fast_failover=bool(fast_failover),
        )
        # Register event callback
        self.client.register_event_callback(self._handle_sia_event)

    async def _try_connect_to_server(self, host: str, port: int, server_name: str) -> bool:
        """Try to connect to a server with multiple attempts.

        Args:
            host: Server host/IP
            port: Server port
            server_name: Server identifier for logging (primary/backup)

        Returns:
            True if connection successful, False otherwise
        """
        for attempt in range(1, self._max_failures_before_failover + 1):
            _LOGGER.info(
                "Attempting to connect to %s server %s:%s (attempt %d/%d)",
                server_name,
                host,
                port,
                attempt,
                self._max_failures_before_failover,
            )

            try:
                # Start the client (launches background tasks)
                await self.client.start()

                # Wait up to 5 seconds for connection to establish
                for _ in range(10):
                    await asyncio.sleep(0.5)
                    client_state = self.client.get_state()

                    if client_state.value == "connected":
                        self._connection_state = "connected"
                        self._connection_failures = 0
                        _LOGGER.info(
                            "Successfully connected to %s server %s:%s",
                            server_name,
                            host,
                            port
                        )
                        return True

                # Connection didn't establish within 5 seconds
                _LOGGER.warning(
                    "Connection attempt %d/%d to %s server timed out (state: %s)",
                    attempt,
                    self._max_failures_before_failover,
                    server_name,
                    client_state.value,
                )

            except Exception as err:
                _LOGGER.warning(
                    "Connection attempt %d/%d to %s server failed: %s",
                    attempt,
                    self._max_failures_before_failover,
                    server_name,
                    err,
                )

            # Stop client before next attempt
            try:
                await self.client.stop()
            except Exception:
                pass

            # Wait before next attempt (except on last attempt)
            if attempt < self._max_failures_before_failover:
                await asyncio.sleep(2)

        return False

    async def async_start(self) -> None:
        """Start the SIA client with failover support."""
        if self.client is None:
            raise RuntimeError("SIA client not initialized")

        device_id = self.client.device_id

        # Try primary server with multiple attempts
        _LOGGER.info(
            "Starting SIA client for device %s on primary server %s:%s",
            device_id,
            self._primary_host,
            self._primary_port,
        )

        self._current_server = "primary"
        primary_success = await self._try_connect_to_server(
            self._primary_host,
            self._primary_port,
            "primary"
        )

        if primary_success:
            self.async_set_updated_data({})  # Trigger initial update
            # Start monitoring task for automatic failover
            if self._backup_host:
                self._monitor_task = asyncio.create_task(self._monitor_connection())
            return

        # Primary failed, try backup if configured
        if self._backup_host:
            _LOGGER.warning(
                "Primary server failed after %d attempts, trying backup server %s:%s",
                self._max_failures_before_failover,
                self._backup_host,
                self._backup_port,
            )

            # Stop current client and create new one with backup server
            try:
                await self.client.stop()
            except Exception:
                pass

            self._create_client(self._backup_host, self._backup_port)
            self._current_server = "backup"

            backup_success = await self._try_connect_to_server(
                self._backup_host,
                self._backup_port,
                "backup"
            )

            if backup_success:
                self.async_set_updated_data({})  # Trigger initial update
                # Start monitoring task
                self._monitor_task = asyncio.create_task(self._monitor_connection())
                return

            # Both servers failed
            _LOGGER.error(
                "Failed to connect to both primary and backup servers after %d attempts each",
                self._max_failures_before_failover,
            )
            self._connection_state = "disconnected"
            raise ConnectionError(
                f"Unable to connect to primary ({self._primary_host}:{self._primary_port}) "
                f"or backup ({self._backup_host}:{self._backup_port}) server after "
                f"{self._max_failures_before_failover} attempts each"
            )

        # No backup configured and primary failed
        _LOGGER.error(
            "Failed to connect to primary server after %d attempts and no backup configured",
            self._max_failures_before_failover,
        )
        self._connection_state = "disconnected"
        raise ConnectionError(
            f"Unable to connect to primary server ({self._primary_host}:{self._primary_port}) "
            f"after {self._max_failures_before_failover} attempts"
        )

    async def async_stop(self) -> None:
        """Stop the SIA client gracefully."""
        if self.client is None:
            return

        _LOGGER.info("Stopping SIA client for device %s", self.client.device_id)

        # Stop monitoring task
        if self._monitor_task:
            self._monitor_task.cancel()
            try:
                await self._monitor_task
            except asyncio.CancelledError:
                pass

        try:
            await self.client.stop()
            self._connection_state = "disconnected"
        except Exception as err:
            _LOGGER.error("Failed to stop SIA client: %s", err)

    async def async_send_event(self, event_code: str, zone: int | None = None) -> None:
        """Send an event to the SIA server."""
        if self.client is None:
            raise RuntimeError("SIA client not initialized")

        _LOGGER.debug("Sending event: event_code=%s, zone=%s", event_code, zone)

        try:
            await self.client.send_event(event_code, zone)
        except Exception as err:
            _LOGGER.error("Failed to send event: %s", err)
            raise

    async def _monitor_connection(self) -> None:
        """Monitor connection health and failover to backup if needed."""
        _LOGGER.debug("Starting connection monitoring task")

        try:
            while True:
                # Get monitor interval from options (default 5 seconds for faster failover)
                monitor_interval = self.entry.options.get(CONF_MONITOR_INTERVAL, DEFAULT_MONITOR_INTERVAL)
                await asyncio.sleep(monitor_interval)

                if self.client is None:
                    continue

                # Get client state
                client_state = self.client.get_state()

                # Check if client is disconnected or reconnecting
                if client_state.value in ["disconnected", "reconnecting"]:
                    # Stop internal reconnection attempts - coordinator manages failover
                    if client_state.value == "reconnecting":
                        _LOGGER.debug("Stopping client internal reconnection, coordinator will handle failover")
                        try:
                            await self.client.stop()
                        except Exception:
                            pass

                    self._connection_failures += 1
                    self._connection_state = client_state.value
                    _LOGGER.warning(
                        "Connection issue detected (%s). Failure count: %d/%d",
                        client_state.value,
                        self._connection_failures,
                        self._max_failures_before_failover,
                    )

                    # If we've exceeded failure threshold, attempt failover
                    if self._connection_failures >= self._max_failures_before_failover:
                        await self._attempt_failover()
                else:
                    # Connection is healthy
                    if self._connection_failures > 0:
                        _LOGGER.info("Connection restored, resetting failure counter")
                        self._connection_failures = 0
                    self._connection_state = "connected"

                    # If we're on backup, periodically check if primary is available again
                    if self._backup_host and self._current_server == "backup":
                        self._failback_check_counter += monitor_interval  # Increment by actual monitoring interval
                        # Check when counter reaches the configured interval
                        if self._failback_check_counter >= self._failback_check_interval:
                            self._failback_check_counter = 0
                            _LOGGER.info(
                                "Checking if primary server is available again (interval: %ds)...",
                                self._failback_check_interval
                            )
                            await self._try_failback_to_primary()

        except asyncio.CancelledError:
            _LOGGER.debug("Connection monitoring task cancelled")
            raise
        except Exception as err:
            _LOGGER.error("Error in connection monitoring: %s", err)

    async def _try_failback_to_primary(self) -> None:
        """Try to failback to primary server if available.

        Tests that primary is not just TCP-connected but fully operational
        by sending a heartbeat and verifying ACK is received.
        """
        _LOGGER.info(
            "Attempting to failback from backup to primary server (%s:%s)",
            self._primary_host,
            self._primary_port,
        )

        # Temporarily test primary server connection without stopping backup
        test_client = SIAClient(
            host=self._primary_host,
            port=self._primary_port,
            device_id=self.entry.data[CONF_DEVICE_ID],
            sequence_path=":memory:",  # Use memory for test
            buffer_path=":memory:",
            max_reconnect_delay=float(
                self.entry.options.get(CONF_RECONNECT_DELAY, DEFAULT_RECONNECT_DELAY)
            ),
            heartbeat_interval=float(
                self.entry.options.get(CONF_HEARTBEAT_INTERVAL, DEFAULT_HEARTBEAT_INTERVAL)
            ),
            ack_timeout=float(
                self.entry.options.get(CONF_ACK_TIMEOUT, DEFAULT_ACK_TIMEOUT)
            ),
            fast_failover=bool(
                self.entry.options.get(CONF_FAST_FAILOVER, DEFAULT_FAST_FAILOVER)
            ),
        )

        try:
            # Try to start and check if it connects
            await test_client.start()

            # Wait up to 5 seconds for connection to establish
            for _ in range(10):
                await asyncio.sleep(0.5)
                if test_client.get_state().value == "connected":
                    break

            # Check if connected
            if test_client.get_state().value != "connected":
                _LOGGER.debug("Primary server TCP connection failed")
                await test_client.stop()
                return

            # Connection established, now test if server is responding to messages
            _LOGGER.debug("Primary server TCP connected, testing heartbeat ACK...")

            # Send a heartbeat and verify it's ACKed
            # The send_heartbeat() method will set state to RECONNECTING if ACK times out
            await test_client.send_heartbeat()

            # Wait a bit to see if heartbeat changes state to RECONNECTING (ACK timeout)
            await asyncio.sleep(2)

            # Check state after heartbeat
            if test_client.get_state().value == "connected":
                # Server is fully operational (heartbeat was ACKed)
                _LOGGER.info("Primary server is fully operational (heartbeat ACKed), failing back...")
                await test_client.stop()

                # Now actually failover to primary
                # Stop current backup client
                if self.client:
                    await self.client.stop()

                # Create new client with primary server
                self._create_client(self._primary_host, self._primary_port)
                self._current_server = "primary"

                # Try to connect
                primary_success = await self._try_connect_to_server(
                    self._primary_host,
                    self._primary_port,
                    "primary"
                )

                if primary_success:
                    _LOGGER.info("Successfully failed back to primary server")
                    self.async_set_updated_data({})
                else:
                    _LOGGER.warning(
                        "Failback to primary failed, staying on backup. Will retry later."
                    )
                    # Recreate backup client
                    self._create_client(self._backup_host, self._backup_port)
                    self._current_server = "backup"
                    await self.client.start()
            else:
                # Server accepted TCP but didn't ACK heartbeat (zombie/unresponsive)
                _LOGGER.warning(
                    "Primary server TCP connected but not responding to heartbeat (no ACK). "
                    "Server may be zombie/unresponsive. Staying on backup."
                )
                await test_client.stop()

        except Exception as err:
            _LOGGER.debug("Primary server test failed: %s", err)
            try:
                await test_client.stop()
            except Exception:
                pass

    async def _attempt_failover(self) -> None:
        """Attempt to failover to the other server with multiple retries."""
        if not self._backup_host:
            _LOGGER.warning("No backup server configured, cannot failover")
            # Reset failure counter to allow monitoring to continue
            self._connection_failures = 0
            return

        original_server = self._current_server

        if self._current_server == "primary":
            target_server = "backup"
            target_host = self._backup_host
            target_port = self._backup_port
            fallback_server = "primary"
            fallback_host = self._primary_host
            fallback_port = self._primary_port
        else:
            target_server = "primary"
            target_host = self._primary_host
            target_port = self._primary_port
            fallback_server = "backup"
            fallback_host = self._backup_host
            fallback_port = self._backup_port

        _LOGGER.warning(
            "Attempting failover from %s to %s server (%s:%s)",
            self._current_server,
            target_server,
            target_host,
            target_port,
        )

        # Stop current client
        try:
            if self.client:
                await self.client.stop()
        except Exception:
            pass

        # Create new client with target server
        self._create_client(target_host, target_port)
        self._current_server = target_server

        # Try to connect with multiple attempts
        failover_success = await self._try_connect_to_server(
            target_host,
            target_port,
            target_server
        )

        if failover_success:
            _LOGGER.info(
                "Successfully failed over to %s server (%s:%s)",
                target_server,
                target_host,
                target_port,
            )
            # Notify entities of server change
            self.async_set_updated_data({})
        else:
            # Target server failed, try to failback to original server
            _LOGGER.warning(
                "Failover to %s server failed after %d attempts. Trying to reconnect to %s server...",
                target_server,
                self._max_failures_before_failover,
                fallback_server,
            )

            # Stop failed client
            try:
                if self.client:
                    await self.client.stop()
            except Exception:
                pass

            # Create client with fallback (original) server
            self._create_client(fallback_host, fallback_port)
            self._current_server = fallback_server

            # Try to reconnect to original server
            fallback_success = await self._try_connect_to_server(
                fallback_host,
                fallback_port,
                fallback_server
            )

            if fallback_success:
                _LOGGER.info(
                    "Successfully reconnected to %s server (%s:%s) after %s failed",
                    fallback_server,
                    fallback_host,
                    fallback_port,
                    target_server,
                )
                # Notify entities
                self.async_set_updated_data({})
            else:
                _LOGGER.error(
                    "Both servers are unreachable. Primary (%s:%s) and Backup (%s:%s) failed after %d attempts each.",
                    self._primary_host,
                    self._primary_port,
                    self._backup_host,
                    self._backup_port,
                    self._max_failures_before_failover,
                )
                self._connection_state = "disconnected"

            # Reset failure counter to allow new failover attempts later
            self._connection_failures = 0

    def _handle_sia_event(self, event_code: str, zone: int | None = None) -> None:
        """Process incoming SIA events."""
        _LOGGER.debug("Received SIA event: event_code=%s, zone=%s", event_code, zone)

        # Store last event
        self._last_event = {
            "event_code": event_code,
            "zone": zone,
            "timestamp": datetime.now().isoformat(),
        }

        # Fire Home Assistant event for automations
        self.hass.bus.fire(
            f"{EVENT_TYPE_PREFIX}_event",
            {
                "event_code": event_code,
                "zone": zone,
                "device_id": self.client.device_id if self.client else None,
                "timestamp": datetime.now().isoformat(),
            },
        )

        # Trigger coordinator update to notify entities
        self.async_set_updated_data(self._last_event)

    @property
    def current_server(self) -> str:
        """Get the currently connected server (primary/backup)."""
        return self._current_server

    @property
    def server_info(self) -> dict[str, Any]:
        """Get information about the currently connected server."""
        if self._current_server == "primary":
            return {
                "server": "primary",
                "host": self._primary_host,
                "port": self._primary_port,
            }
        else:
            return {
                "server": "backup",
                "host": self._backup_host,
                "port": self._backup_port,
            }

    @property
    def connection_state(self) -> str:
        """Return the current connection state."""
        return self._connection_state

    @property
    def last_event(self) -> dict[str, Any] | None:
        """Return the last received event."""
        return self._last_event

    @property
    def buffered_messages(self) -> int:
        """Return the number of buffered messages."""
        if self.client is None:
            return 0
        return self.client.get_buffered_count()

    @property
    def network_status_main(self) -> str:
        """Return TCP connection status for primary/main server."""
        if self._current_server == "primary" and self.client is not None:
            # Connected to primary
            current_server = self.client.get_current_server()
            if current_server and "TCP only" not in current_server:
                return "connected"
            elif current_server:
                return "connecting"
        return "disconnected"

    @property
    def network_status_backup(self) -> str:
        """Return TCP connection status for backup server."""
        if not self._backup_host:
            return "not_configured"
        if self._current_server == "backup" and self.client is not None:
            # Connected to backup
            current_server = self.client.get_current_server()
            if current_server and "TCP only" not in current_server:
                return "connected"
            elif current_server:
                return "connecting"
        return "disconnected"

    async def _async_update_data(self) -> dict[str, Any]:
        """Update data (not used, push-based)."""
        return self._last_event or {}

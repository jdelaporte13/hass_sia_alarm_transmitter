"""Config flow for SIA Client integration."""

import logging
from typing import Any

from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.data_entry_flow import FlowResult
import voluptuous as vol

from .core.client import SIAClient

from .const import (
    CONF_ACK_TIMEOUT,
    CONF_BACKUP_HOST,
    CONF_BACKUP_PORT,
    CONF_BUFFER_SIZE,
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
    DEFAULT_BACKUP_HOST,
    DEFAULT_BACKUP_PORT,
    DEFAULT_BUFFER_SIZE,
    DEFAULT_DEVICE_ID,
    DEFAULT_FAILBACK_CHECK_INTERVAL,
    DEFAULT_FAST_FAILOVER,
    DEFAULT_HEARTBEAT_INTERVAL,
    DEFAULT_HOST,
    DEFAULT_MAX_FAILURES_BEFORE_FAILOVER,
    DEFAULT_MONITOR_INTERVAL,
    DEFAULT_PORT,
    DEFAULT_RECONNECT_DELAY,
    DOMAIN,
)

_LOGGER = logging.getLogger(__name__)


class SIAClientConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for SIA Client."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Handle the initial step."""
        errors: dict[str, str] = {}

        if user_input is not None:
            # Validate the input
            try:
                info = await self._validate_input(user_input)
            except CannotConnect:
                errors["base"] = "cannot_connect"
            except InvalidDeviceID:
                errors["device_id"] = "invalid_device_id"
            except Exception:  # pylint: disable=broad-except
                _LOGGER.exception("Unexpected exception")
                errors["base"] = "unknown"
            else:
                # Check if already configured
                await self.async_set_unique_id(str(user_input[CONF_DEVICE_ID]))
                self._abort_if_unique_id_configured()

                # Create entry
                return self.async_create_entry(title=info["title"], data=user_input)

        # Show form
        data_schema = vol.Schema({
            vol.Required(CONF_HOST, default=DEFAULT_HOST): str,
            vol.Required(CONF_PORT, default=DEFAULT_PORT): int,
            vol.Optional(CONF_BACKUP_HOST, default=DEFAULT_BACKUP_HOST): str,
            vol.Optional(CONF_BACKUP_PORT, default=DEFAULT_BACKUP_PORT): int,
            vol.Required(CONF_DEVICE_ID, default=DEFAULT_DEVICE_ID): int,
        })

        return self.async_show_form(
            step_id="user",
            data_schema=data_schema,
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Handle reconfiguration of the integration."""
        errors: dict[str, str] = {}

        # Get the config entry being reconfigured
        entry = self.hass.config_entries.async_get_entry(self.context["entry_id"])

        if user_input is not None:
            # Validate the new input
            try:
                await self._validate_input(user_input)
            except CannotConnect:
                errors["base"] = "cannot_connect"
            except InvalidDeviceID:
                errors["device_id"] = "invalid_device_id"
            except Exception:  # pylint: disable=broad-except
                _LOGGER.exception("Unexpected exception during reconfiguration")
                errors["base"] = "unknown"
            else:
                # Update the config entry
                self.hass.config_entries.async_update_entry(
                    entry,
                    data=user_input,
                )
                # Reload the entry to apply changes
                await self.hass.config_entries.async_reload(entry.entry_id)
                return self.async_abort(reason="reconfigure_successful")

        # Show form with current values
        current_data = entry.data
        data_schema = vol.Schema({
            vol.Required(CONF_HOST, default=current_data.get(CONF_HOST, DEFAULT_HOST)): str,
            vol.Required(CONF_PORT, default=current_data.get(CONF_PORT, DEFAULT_PORT)): int,
            vol.Optional(CONF_BACKUP_HOST, default=current_data.get(CONF_BACKUP_HOST, DEFAULT_BACKUP_HOST)): str,
            vol.Optional(CONF_BACKUP_PORT, default=current_data.get(CONF_BACKUP_PORT, DEFAULT_BACKUP_PORT)): int,
            vol.Required(CONF_DEVICE_ID, default=current_data.get(CONF_DEVICE_ID, DEFAULT_DEVICE_ID)): int,
        })

        return self.async_show_form(
            step_id="reconfigure",
            data_schema=data_schema,
            errors=errors,
        )

    async def async_step_import(self, import_config: dict[str, Any]) -> FlowResult:
        """Import a config entry from configuration.yaml."""
        _LOGGER.debug("Importing SIA Client config: %s", import_config)

        # Validate the import config
        try:
            await self._validate_input(import_config)
        except Exception as err:  # pylint: disable=broad-except
            _LOGGER.error("Failed to import config: %s", err)
            return self.async_abort(reason="cannot_connect")

        # Check if already configured
        await self.async_set_unique_id(str(import_config[CONF_DEVICE_ID]))
        self._abort_if_unique_id_configured()

        # Create entry
        return self.async_create_entry(
            title=f"SIA Device {import_config[CONF_DEVICE_ID]}",
            data=import_config,
        )

    async def _validate_input(self, user_input: dict[str, Any]) -> dict[str, str]:
        """Validate the user input allows us to connect.

        Args:
            user_input: User input data

        Returns:
            Dictionary with "title" key containing the entry title

        Raises:
            CannotConnect: If connection to the server fails
            InvalidDeviceID: If device ID is out of valid range
        """
        host = user_input[CONF_HOST]
        port = user_input[CONF_PORT]
        device_id = user_input[CONF_DEVICE_ID]

        # Validate device ID range
        if not 1 <= device_id <= 9999:
            raise InvalidDeviceID

        # Test connection by creating a temporary client
        # Use :memory: for validation to avoid blocking file operations
        client = SIAClient(
            host=host,
            port=port,
            device_id=device_id,
            sequence_path=":memory:",
            buffer_path=":memory:",
        )

        try:
            # Try to start the client
            await client.start()

            # Wait a bit to see if connection succeeds
            import asyncio
            await asyncio.sleep(2)

            # Stop the client
            await client.stop()

        except Exception as err:
            _LOGGER.error("Failed to connect to SIA server: %s", err)
            raise CannotConnect from err

        # Return info that you want to store in the config entry
        return {"title": f"SIA Device {device_id}"}

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: config_entries.ConfigEntry):
        """Get the options flow for this handler."""
        return SIAClientOptionsFlowHandler()


class SIAClientOptionsFlowHandler(config_entries.OptionsFlow):
    """Handle options flow for SIA Client."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Manage the options."""
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)

        # Get current options or defaults
        options = self.config_entry.options
        heartbeat_interval = options.get(
            CONF_HEARTBEAT_INTERVAL, DEFAULT_HEARTBEAT_INTERVAL
        )
        reconnect_delay = options.get(CONF_RECONNECT_DELAY, DEFAULT_RECONNECT_DELAY)
        buffer_size = options.get(CONF_BUFFER_SIZE, DEFAULT_BUFFER_SIZE)
        max_failures = options.get(
            CONF_MAX_FAILURES_BEFORE_FAILOVER, DEFAULT_MAX_FAILURES_BEFORE_FAILOVER
        )
        failback_interval = options.get(
            CONF_FAILBACK_CHECK_INTERVAL, DEFAULT_FAILBACK_CHECK_INTERVAL
        )
        ack_timeout = options.get(CONF_ACK_TIMEOUT, DEFAULT_ACK_TIMEOUT)
        fast_failover = options.get(CONF_FAST_FAILOVER, DEFAULT_FAST_FAILOVER)
        monitor_interval = options.get(CONF_MONITOR_INTERVAL, DEFAULT_MONITOR_INTERVAL)

        data_schema = vol.Schema({
            vol.Optional(
                CONF_HEARTBEAT_INTERVAL, default=heartbeat_interval
            ): int,
            vol.Optional(CONF_RECONNECT_DELAY, default=reconnect_delay): int,
            vol.Optional(CONF_BUFFER_SIZE, default=buffer_size): int,
            vol.Optional(
                CONF_MAX_FAILURES_BEFORE_FAILOVER, default=max_failures
            ): int,
            vol.Optional(
                CONF_FAILBACK_CHECK_INTERVAL, default=failback_interval
            ): int,
            vol.Optional(CONF_ACK_TIMEOUT, default=ack_timeout): vol.All(
                vol.Coerce(float), vol.Range(min=1.0, max=60.0)
            ),
            vol.Optional(CONF_FAST_FAILOVER, default=fast_failover): bool,
            vol.Optional(CONF_MONITOR_INTERVAL, default=monitor_interval): vol.All(
                vol.Coerce(int), vol.Range(min=1, max=60)
            ),
        })

        return self.async_show_form(
            step_id="init",
            data_schema=data_schema,
        )


class CannotConnect(Exception):
    """Error to indicate we cannot connect."""


class InvalidDeviceID(Exception):
    """Error to indicate the device ID is invalid."""

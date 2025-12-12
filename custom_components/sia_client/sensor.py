"""Sensor platform for SIA Client integration."""

import logging
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import SIAClientCoordinator
from .const import DEFAULT_NAME, DOMAIN

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up SIA Client sensors from a config entry."""
    coordinator = hass.data[DOMAIN][entry.entry_id]

    # Create sensor entities
    entities = [
        SIAConnectionStateSensor(coordinator, entry),
        SIACurrentServerSensor(coordinator, entry),
        SIANetworkStatusMainSensor(coordinator, entry),
        SIANetworkStatusBackupSensor(coordinator, entry),
        SIABufferedMessagesSensor(coordinator, entry),
    ]

    async_add_entities(entities)
    _LOGGER.debug("Added SIA Client sensor entities")


class SIAConnectionStateSensor(SensorEntity):
    """Sensor showing connection state."""

    _attr_has_entity_name = True
    _attr_name = "Connection State"

    def __init__(
        self, coordinator: SIAClientCoordinator, entry: ConfigEntry
    ) -> None:
        """Initialize the sensor."""
        self._coordinator = coordinator
        self._entry = entry
        self._attr_unique_id = f"{entry.entry_id}_connection_state"

    @property
    def device_info(self) -> dict[str, Any]:
        """Return device information."""
        return {
            "identifiers": {(DOMAIN, self._entry.entry_id)},
            "name": DEFAULT_NAME,
            "manufacturer": "Somfy",
            "model": "SIA Alarm System",
            "sw_version": "2.0.0",
        }

    @property
    def native_value(self) -> str:
        """Return the state of the sensor."""
        state = self._coordinator.connection_state
        # Capitalize first letter for display
        return state.capitalize() if state else "Unknown"

    @property
    def icon(self) -> str:
        """Return icon based on connection state."""
        state = self._coordinator.connection_state
        if state == "connected":
            return "mdi:lan-connect"
        elif state == "disconnected":
            return "mdi:lan-disconnect"
        elif state in ["connecting", "reconnecting"]:
            return "mdi:lan-pending"
        return "mdi:help-circle"

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return additional state attributes."""
        return {
            "raw_state": self._coordinator.connection_state,
        }

    async def async_added_to_hass(self) -> None:
        """When entity is added to hass."""
        await super().async_added_to_hass()

        # Subscribe to coordinator updates
        self.async_on_remove(
            self._coordinator.async_add_listener(self._handle_coordinator_update)
        )

    @callback
    def _handle_coordinator_update(self) -> None:
        """Handle updated data from the coordinator."""
        self.async_write_ha_state()


class SIACurrentServerSensor(SensorEntity):
    """Sensor showing current server (primary/backup)."""

    _attr_has_entity_name = True
    _attr_name = "Current Server"

    def __init__(
        self, coordinator: SIAClientCoordinator, entry: ConfigEntry
    ) -> None:
        """Initialize the sensor."""
        self._coordinator = coordinator
        self._entry = entry
        self._attr_unique_id = f"{entry.entry_id}_current_server"

    @property
    def device_info(self) -> dict[str, Any]:
        """Return device information."""
        return {
            "identifiers": {(DOMAIN, self._entry.entry_id)},
            "name": DEFAULT_NAME,
            "manufacturer": "Somfy",
            "model": "SIA Alarm System",
            "sw_version": "2.0.0",
        }

    @property
    def native_value(self) -> str:
        """Return the state of the sensor."""
        server = self._coordinator.current_server
        # Capitalize for display
        return server.capitalize() if server else "Unknown"

    @property
    def icon(self) -> str:
        """Return icon based on current server."""
        server = self._coordinator.current_server
        if server == "primary":
            return "mdi:server"
        elif server == "backup":
            return "mdi:server-network"
        return "mdi:help-circle"

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return additional state attributes."""
        server_info = self._coordinator.server_info
        return {
            "server_host": server_info["host"],
            "server_port": server_info["port"],
        }

    async def async_added_to_hass(self) -> None:
        """When entity is added to hass."""
        await super().async_added_to_hass()

        # Subscribe to coordinator updates
        self.async_on_remove(
            self._coordinator.async_add_listener(self._handle_coordinator_update)
        )

    @callback
    def _handle_coordinator_update(self) -> None:
        """Handle updated data from the coordinator."""
        self.async_write_ha_state()


class SIABufferedMessagesSensor(SensorEntity):
    """Sensor showing number of buffered messages."""

    _attr_has_entity_name = True
    _attr_name = "Buffered Messages"
    _attr_native_unit_of_measurement = "messages"
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(
        self, coordinator: SIAClientCoordinator, entry: ConfigEntry
    ) -> None:
        """Initialize the sensor."""
        self._coordinator = coordinator
        self._entry = entry
        self._attr_unique_id = f"{entry.entry_id}_buffered_messages"

    @property
    def device_info(self) -> dict[str, Any]:
        """Return device information."""
        return {
            "identifiers": {(DOMAIN, self._entry.entry_id)},
            "name": DEFAULT_NAME,
            "manufacturer": "Somfy",
            "model": "SIA Alarm System",
            "sw_version": "2.0.0",
        }

    @property
    def native_value(self) -> int:
        """Return the state of the sensor."""
        return self._coordinator.buffered_messages

    @property
    def icon(self) -> str:
        """Return icon based on buffered message count."""
        count = self._coordinator.buffered_messages
        if count == 0:
            return "mdi:inbox"
        elif count < 10:
            return "mdi:inbox-arrow-up"
        else:
            return "mdi:inbox-full"

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return additional state attributes."""
        count = self._coordinator.buffered_messages
        if count == 0:
            status = "No pending messages"
        elif count == 1:
            status = "1 message waiting"
        else:
            status = f"{count} messages waiting"

        return {
            "status": status,
        }

    async def async_added_to_hass(self) -> None:
        """When entity is added to hass."""
        await super().async_added_to_hass()

        # Subscribe to coordinator updates
        self.async_on_remove(
            self._coordinator.async_add_listener(self._handle_coordinator_update)
        )

    @callback
    def _handle_coordinator_update(self) -> None:
        """Handle updated data from the coordinator."""
        self.async_write_ha_state()


class SIANetworkStatusMainSensor(SensorEntity):
    """Sensor showing TCP network status for primary/main server."""

    _attr_has_entity_name = True
    _attr_name = "Network Status Main"

    def __init__(
        self, coordinator: SIAClientCoordinator, entry: ConfigEntry
    ) -> None:
        """Initialize the sensor."""
        self._coordinator = coordinator
        self._entry = entry
        self._attr_unique_id = f"{entry.entry_id}_network_status_main"

    @property
    def device_info(self) -> dict[str, Any]:
        """Return device information."""
        return {
            "identifiers": {(DOMAIN, self._entry.entry_id)},
            "name": DEFAULT_NAME,
            "manufacturer": "Somfy",
            "model": "SIA Alarm System",
            "sw_version": "2.0.0",
        }

    @property
    def native_value(self) -> str:
        """Return the state of the sensor."""
        status = self._coordinator.network_status_main
        # Capitalize for display
        return status.replace("_", " ").title()

    @property
    def icon(self) -> str:
        """Return icon based on network status."""
        status = self._coordinator.network_status_main
        if status == "connected":
            return "mdi:lan-connect"
        elif status == "connecting":
            return "mdi:lan-pending"
        elif status == "disconnected":
            return "mdi:lan-disconnect"
        return "mdi:help-circle"

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return additional state attributes."""
        return {
            "raw_status": self._coordinator.network_status_main,
            "server_type": "primary",
        }

    async def async_added_to_hass(self) -> None:
        """When entity is added to hass."""
        await super().async_added_to_hass()

        # Subscribe to coordinator updates
        self.async_on_remove(
            self._coordinator.async_add_listener(self._handle_coordinator_update)
        )

    @callback
    def _handle_coordinator_update(self) -> None:
        """Handle updated data from the coordinator."""
        self.async_write_ha_state()


class SIANetworkStatusBackupSensor(SensorEntity):
    """Sensor showing TCP network status for backup server."""

    _attr_has_entity_name = True
    _attr_name = "Network Status Backup"

    def __init__(
        self, coordinator: SIAClientCoordinator, entry: ConfigEntry
    ) -> None:
        """Initialize the sensor."""
        self._coordinator = coordinator
        self._entry = entry
        self._attr_unique_id = f"{entry.entry_id}_network_status_backup"

    @property
    def device_info(self) -> dict[str, Any]:
        """Return device information."""
        return {
            "identifiers": {(DOMAIN, self._entry.entry_id)},
            "name": DEFAULT_NAME,
            "manufacturer": "Somfy",
            "model": "SIA Alarm System",
            "sw_version": "2.0.0",
        }

    @property
    def native_value(self) -> str:
        """Return the state of the sensor."""
        status = self._coordinator.network_status_backup
        # Capitalize for display
        return status.replace("_", " ").title()

    @property
    def icon(self) -> str:
        """Return icon based on network status."""
        status = self._coordinator.network_status_backup
        if status == "connected":
            return "mdi:lan-connect"
        elif status == "connecting":
            return "mdi:lan-pending"
        elif status == "disconnected":
            return "mdi:lan-disconnect"
        elif status == "not_configured":
            return "mdi:lan-off"
        return "mdi:help-circle"

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return additional state attributes."""
        return {
            "raw_status": self._coordinator.network_status_backup,
            "server_type": "backup",
        }

    async def async_added_to_hass(self) -> None:
        """When entity is added to hass."""
        await super().async_added_to_hass()

        # Subscribe to coordinator updates
        self.async_on_remove(
            self._coordinator.async_add_listener(self._handle_coordinator_update)
        )

    @callback
    def _handle_coordinator_update(self) -> None:
        """Handle updated data from the coordinator."""
        self.async_write_ha_state()

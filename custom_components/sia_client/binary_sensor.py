"""Binary sensor platform for SIA Client integration."""

import logging
from datetime import datetime, timedelta
from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import SIAClientCoordinator
from .const import (
    DEFAULT_NAME,
    DOMAIN,
    EVENT_NAR,
    EVENT_NAT,
    EVENT_NNR,
    EVENT_NNT,
    EVENT_NRP,
    EVENT_NXR,
    EVENT_NXT,
)

_LOGGER = logging.getLogger(__name__)

# Timeout for considering a problem resolved if no restore event received
PROBLEM_TIMEOUT = timedelta(hours=24)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up SIA Client binary sensors from a config entry."""
    coordinator = hass.data[DOMAIN][entry.entry_id]

    # Create binary sensor entities
    entities = [
        SIABatteryBinarySensor(coordinator, entry),
        SIAPowerBinarySensor(coordinator, entry),
        SIANetworkBinarySensor(coordinator, entry),
    ]

    async_add_entities(entities)
    _LOGGER.debug("Added SIA Client binary sensor entities")


class SIABatteryBinarySensor(BinarySensorEntity):
    """Binary sensor for transmitter battery status (NXT/NXR)."""

    _attr_has_entity_name = True
    _attr_name = "Transmitter Battery"
    _attr_device_class = BinarySensorDeviceClass.BATTERY

    def __init__(
        self, coordinator: SIAClientCoordinator, entry: ConfigEntry
    ) -> None:
        """Initialize the binary sensor."""
        self._coordinator = coordinator
        self._entry = entry
        self._attr_unique_id = f"{entry.entry_id}_transmitter_battery"
        self._is_on = False  # False = OK, True = Low Battery
        self._last_event_time: datetime | None = None
        self._last_event_code: str | None = None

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
    def is_on(self) -> bool:
        """Return true if battery is low."""
        # Auto-resolve if problem is old and no restore event received
        if self._is_on and self._last_event_time:
            if datetime.now() - self._last_event_time > PROBLEM_TIMEOUT:
                self._is_on = False
        return self._is_on

    @property
    def icon(self) -> str:
        """Return icon based on battery state."""
        if self._is_on:
            return "mdi:battery-alert"
        return "mdi:battery-check"

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return additional state attributes."""
        attributes = {
            "last_event": self._last_event_code,
        }
        if self._last_event_time:
            attributes["last_event_time"] = self._last_event_time.isoformat()
        return attributes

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
        if self._coordinator.last_event:
            event_code = self._coordinator.last_event.get("event_code")

            if event_code == EVENT_NXT:
                # Transmitter Low Battery
                self._is_on = True
                self._last_event_code = event_code
                self._last_event_time = datetime.now()
                _LOGGER.warning("Transmitter battery low detected")

            elif event_code == EVENT_NXR:
                # Transmitter Battery Restore
                self._is_on = False
                self._last_event_code = event_code
                self._last_event_time = datetime.now()
                _LOGGER.info("Transmitter battery restored")

        self.async_write_ha_state()


class SIAPowerBinarySensor(BinarySensorEntity):
    """Binary sensor for AC power status (NAT/NAR)."""

    _attr_has_entity_name = True
    _attr_name = "AC Power"
    _attr_device_class = BinarySensorDeviceClass.POWER

    def __init__(
        self, coordinator: SIAClientCoordinator, entry: ConfigEntry
    ) -> None:
        """Initialize the binary sensor."""
        self._coordinator = coordinator
        self._entry = entry
        self._attr_unique_id = f"{entry.entry_id}_ac_power"
        self._is_on = True  # True = OK, False = Trouble
        self._last_event_time: datetime | None = None
        self._last_event_code: str | None = None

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
    def is_on(self) -> bool:
        """Return true if AC power is OK."""
        # Auto-resolve if problem is old and no restore event received
        if not self._is_on and self._last_event_time:
            if datetime.now() - self._last_event_time > PROBLEM_TIMEOUT:
                self._is_on = True
        return self._is_on

    @property
    def icon(self) -> str:
        """Return icon based on power state."""
        if self._is_on:
            return "mdi:power-plug"
        return "mdi:power-plug-off"

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return additional state attributes."""
        attributes = {
            "last_event": self._last_event_code,
        }
        if self._last_event_time:
            attributes["last_event_time"] = self._last_event_time.isoformat()
        return attributes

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
        if self._coordinator.last_event:
            event_code = self._coordinator.last_event.get("event_code")

            if event_code == EVENT_NAT:
                # AC Trouble
                self._is_on = False
                self._last_event_code = event_code
                self._last_event_time = datetime.now()
                _LOGGER.warning("AC power trouble detected")

            elif event_code == EVENT_NAR:
                # AC Restore
                self._is_on = True
                self._last_event_code = event_code
                self._last_event_time = datetime.now()
                _LOGGER.info("AC power restored")

        self.async_write_ha_state()


class SIANetworkBinarySensor(BinarySensorEntity):
    """Binary sensor for network status (NNT/NNR/NRP)."""

    _attr_has_entity_name = True
    _attr_name = "Network Status"
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY

    def __init__(
        self, coordinator: SIAClientCoordinator, entry: ConfigEntry
    ) -> None:
        """Initialize the binary sensor."""
        self._coordinator = coordinator
        self._entry = entry
        self._attr_unique_id = f"{entry.entry_id}_network_status"
        self._is_on = True  # True = OK, False = Trouble
        self._last_event_time: datetime | None = None
        self._last_event_code: str | None = None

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
    def is_on(self) -> bool:
        """Return true if network is OK."""
        # Auto-resolve if problem is old and no restore event received
        if not self._is_on and self._last_event_time:
            if datetime.now() - self._last_event_time > PROBLEM_TIMEOUT:
                self._is_on = True
        return self._is_on

    @property
    def icon(self) -> str:
        """Return icon based on network state."""
        if self._is_on:
            return "mdi:network"
        return "mdi:network-off"

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return additional state attributes."""
        attributes = {
            "last_event": self._last_event_code,
        }
        if self._last_event_time:
            attributes["last_event_time"] = self._last_event_time.isoformat()
        return attributes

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
        if self._coordinator.last_event:
            event_code = self._coordinator.last_event.get("event_code")

            if event_code == EVENT_NNT:
                # Network Trouble
                self._is_on = False
                self._last_event_code = event_code
                self._last_event_time = datetime.now()
                _LOGGER.warning("Network trouble detected")

            elif event_code in [EVENT_NNR, EVENT_NRP]:
                # Network Restore or Restore Path
                self._is_on = True
                self._last_event_code = event_code
                self._last_event_time = datetime.now()
                _LOGGER.info(f"Network restored ({event_code})")

        self.async_write_ha_state()

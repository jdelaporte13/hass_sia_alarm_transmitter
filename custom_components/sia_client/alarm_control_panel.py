"""Alarm control panel platform for SIA Client."""

import logging
from datetime import datetime
from typing import Any

from homeassistant.components.alarm_control_panel import (
    AlarmControlPanelEntity,
    AlarmControlPanelEntityFeature,
    AlarmControlPanelState,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import SIAClientCoordinator
from .const import (
    DEFAULT_NAME,
    DOMAIN,
    EVENT_NBA,
    EVENT_NCL,
    EVENT_NOP,
)

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up SIA Client alarm control panel from a config entry."""
    coordinator = hass.data[DOMAIN][entry.entry_id]

    # Create alarm control panel entity
    entity = SIAAlarmControlPanel(coordinator, entry)
    async_add_entities([entity])

    _LOGGER.debug("Added SIA alarm control panel entity")


class SIAAlarmControlPanel(AlarmControlPanelEntity):
    """Representation of a SIA alarm control panel."""

    _attr_has_entity_name = True
    _attr_name = None
    _attr_code_arm_required = False

    def __init__(
        self, coordinator: SIAClientCoordinator, entry: ConfigEntry
    ) -> None:
        """Initialize the alarm control panel."""
        self._coordinator = coordinator
        self._entry = entry
        self._attr_unique_id = f"{entry.entry_id}_alarm_panel"
        self._state = AlarmControlPanelState.DISARMED
        self._last_event_code: str | None = None
        self._last_event_time: datetime | None = None

        # Set supported features
        self._attr_supported_features = (
            AlarmControlPanelEntityFeature.ARM_AWAY
            | AlarmControlPanelEntityFeature.ARM_HOME
        )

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
    def alarm_state(self) -> AlarmControlPanelState | None:
        """Return the state of the alarm control panel."""
        return self._state

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return the state attributes."""
        attributes = {
            "device_id": self._coordinator.client.device_id if self._coordinator.client else None,
            "connection_state": self._coordinator.connection_state,
            "buffered_messages": self._coordinator.buffered_messages,
            "current_server": self._coordinator.current_server,
        }

        # Add server details
        server_info = self._coordinator.server_info
        attributes["server_host"] = server_info["host"]
        attributes["server_port"] = server_info["port"]

        if self._last_event_code:
            attributes["last_event"] = self._last_event_code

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
            zone = self._coordinator.last_event.get("zone")

            if event_code:
                self._process_sia_event(event_code, zone)

        self.async_write_ha_state()

    def _process_sia_event(self, event_code: str, zone: int | None = None) -> None:
        """Process SIA event and update alarm state.

        Args:
            event_code: SIA event code (e.g., NBA, NCL, NOP)
            zone: Optional zone number
        """
        _LOGGER.debug("Processing SIA event: %s (zone: %s)", event_code, zone)

        # Update last event tracking
        self._last_event_code = event_code
        self._last_event_time = datetime.now()

        # Map SIA event codes to alarm states
        if event_code == EVENT_NOP:
            # Open/Disarm event
            self._state = AlarmControlPanelState.DISARMED
            _LOGGER.info("Alarm disarmed")

        elif event_code == EVENT_NCL:
            # Close/Arm event
            # For now, we assume armed_away; could be enhanced to distinguish
            # between away and home based on additional context
            self._state = AlarmControlPanelState.ARMED_AWAY
            _LOGGER.info("Alarm armed (away)")

        elif event_code == EVENT_NBA:
            # Burglary alarm
            self._state = AlarmControlPanelState.TRIGGERED
            _LOGGER.warning("Alarm triggered! Zone: %s", zone)

        else:
            # Other events don't change the alarm state
            _LOGGER.debug("Event %s does not change alarm state", event_code)

    async def async_alarm_disarm(self, code: str | None = None) -> None:
        """Send disarm command.

        Args:
            code: Optional code (not used currently)
        """
        _LOGGER.info("Disarming alarm")

        try:
            # Send NOP (Open/Disarm) event
            await self._coordinator.async_send_event(EVENT_NOP)

            # Update state optimistically
            self._state = AlarmControlPanelState.DISARMED
            self.async_write_ha_state()

        except Exception as err:
            _LOGGER.error("Failed to disarm alarm: %s", err)
            raise

    async def async_alarm_arm_away(self, code: str | None = None) -> None:
        """Send arm away command.

        Args:
            code: Optional code (not used currently)
        """
        _LOGGER.info("Arming alarm (away)")

        try:
            # Send NCL (Close/Arm) event
            await self._coordinator.async_send_event(EVENT_NCL)

            # Update state optimistically
            self._state = AlarmControlPanelState.ARMED_AWAY
            self.async_write_ha_state()

        except Exception as err:
            _LOGGER.error("Failed to arm alarm (away): %s", err)
            raise

    async def async_alarm_arm_home(self, code: str | None = None) -> None:
        """Send arm home command.

        Args:
            code: Optional code (not used currently)
        """
        _LOGGER.info("Arming alarm (home)")

        try:
            # Send NCL (Close/Arm) event
            # Note: SIA protocol doesn't distinguish between away and home
            # This sends the same event as arm_away
            await self._coordinator.async_send_event(EVENT_NCL)

            # Update state optimistically
            self._state = AlarmControlPanelState.ARMED_HOME
            self.async_write_ha_state()

        except Exception as err:
            _LOGGER.error("Failed to arm alarm (home): %s", err)
            raise

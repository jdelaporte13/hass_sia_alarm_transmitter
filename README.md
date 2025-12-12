# Home Assistant SIA Client Integration

[![GitHub Release][releases-shield]][releases]
[![License][license-shield]](LICENSE.txt)
[![hacs][hacsbadge]][hacs]

A robust Home Assistant integration for SIA DC-03 protocol alarm systems, with advanced connection management and automatic reconnection.

## Features

- **SIA DC-03 Protocol Support**: Full implementation of the Security Industry Association DC-03 protocol
- **Automatic Reconnection**: Persistent connection with intelligent reconnection on failures
- **Dual Server Support**: Primary and backup server with automatic failover
- **Message Buffering**: Messages are buffered during disconnection and sent when connection is restored
- **Connection Modes**:
  - **Fast Failover Mode**: Instant switch to backup server on connection loss (default)
  - **Standard Mode**: Wait for ACK timeout before switching servers
- **Persistent State**: Sequence numbers and buffered messages survive Home Assistant restarts
- **Configurable Parameters**: Timeouts, delays, and connection behavior fully customizable

## Installation

### HACS (Recommended)

1. Open HACS in Home Assistant
2. Go to "Integrations"
3. Click the three dots in the top right corner
4. Select "Custom repositories"
5. Add this repository URL: `https://github.com/jdelaporte13/hass_sia_alarm_transmitter`
6. Select category "Integration"
7. Click "Install"
8. Restart Home Assistant

### Manual Installation

1. Copy the `custom_components/sia_client` directory to your Home Assistant `custom_components` directory
2. Restart Home Assistant

## Configuration

### Via UI

1. Go to Settings → Devices & Services
2. Click "Add Integration"
3. Search for "SIA Client"
4. Follow the configuration steps:
   - **Device ID**: Your SIA device ID (e.g., 6652)
   - **Primary Server**: IP address and port of your monitoring station
   - **Backup Server** (optional): Backup monitoring station for failover
   - **Reconnection Delay**: Time to wait between reconnection attempts (default: 30s)
   - **ACK Timeout**: Maximum time to wait for server acknowledgment (default: 10s)
   - **Max Failures Before Failover**: Number of failures before switching to backup (default: 3)
   - **Fast Failover Mode**: Enable instant failover on connection loss (default: enabled)

## Usage

### Sending Events

The integration creates a service `sia_client.send_event` that you can use in automations:

```yaml
service: sia_client.send_event
data:
  event_code: "NCL"  # Close alarm
```

Common SIA event codes:
- `NCL`: Close (alarm system armed)
- `NOP`: Open (alarm system disarmed)  
- `NBA1`: Burglary alarm zone 1
- `NRP`: Restore

### Example Automation

```yaml
automation:
  - alias: "Send alarm armed status"
    trigger:
      - platform: state
        entity_id: alarm_control_panel.home
        to: "armed_away"
    action:
      - service: sia_client.send_event
        data:
          event_code: "NCL"
```

## Connection States

The integration maintains the following connection states:

- **DISCONNECTED**: No connection to server
- **CONNECTING**: Attempting to establish connection
- **CONNECTED**: Fully connected and ready to send messages
- **RECONNECTING**: Waiting before reconnection attempt

## Failover Behavior

### Fast Failover Mode (Default)

- Instant detection of connection loss via EOF
- Immediate switch to backup server
- Best for critical alarm systems requiring minimal downtime

### Standard Mode

- Waits for ACK timeout before declaring connection dead
- More conservative, avoids rapid switching
- Better for unstable networks with intermittent issues

## Message Buffering

Messages sent while disconnected are automatically buffered and will be sent when connection is restored. The buffer is persisted across Home Assistant restarts.

## Testing Tools

The `tools` directory contains utilities for testing:

- `sia_server.py`: Mock SIA server for testing
- `sia_client_cli.py`: Command-line SIA client for testing

## Troubleshooting

### Enable Debug Logging

Add to your `configuration.yaml`:

```yaml
logger:
  default: info
  logs:
    custom_components.sia_client: debug
```

### Check Connection Status

Monitor the integration logs for connection state transitions and any errors.

## Architecture

This integration implements a robust 4-state connection manager:

```
DISCONNECTED → CONNECTING → CONNECTED
            ↓              ↓
            ← RECONNECTING ←
```

Key components:
- **Connection Manager**: TCP connection with automatic reconnection
- **Message Buffer**: Persistent message queue during disconnections
- **Sequence Counter**: Maintains message sequence across restarts
- **CRC Calculator**: SIA protocol checksum validation
- **Reconnection Manager**: Configurable retry logic

## License

This project is licensed under the MIT License - see the [LICENSE.txt](LICENSE.txt) file for details.

## Credits

Based on the SIA DC-03 protocol specification (ANSI/SIA DC-03).

## Contributing

Contributions are welcome! Please feel free to submit a Pull Request.

---

[releases-shield]: https://img.shields.io/github/release/jdelaporte13/hass_sia_alarm_transmitter.svg
[releases]: https://github.com/jdelaporte13/hass_sia_alarm_transmitter/releases
[license-shield]: https://img.shields.io/github/license/jdelaporte13/hass_sia_alarm_transmitter.svg
[hacs]: https://github.com/hacs/integration
[hacsbadge]: https://img.shields.io/badge/HACS-Custom-orange.svg

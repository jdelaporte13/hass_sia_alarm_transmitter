"""SIA protocol constants and event codes.

Based on SPECIFICATION_PROTOCOLE_SIA_SOMFY.md v1.7 Section 5.
"""

from typing import Dict

# Message delimiters
LF = 0x0A  # Line Feed - message start
CR = 0x0D  # Carriage Return - message end

# SIA Event Codes
# Format: <Qualifier><EventType><Zone>
# Qualifier: N=New event, R=Restore
# EventType: 2-character SIA code
# Zone: 0-999 (0 for system events)

EVENT_CODES: Dict[str, str] = {
    # Alarm Codes (with zones)
    "NBA1": "Burglary Alarm Zone 1 - Motion detection",
    "NBA2": "Burglary Alarm Zone 2 - Door/window sensor",
    # Note: NBA3-NBA999 are valid but not pre-defined

    # Control Codes (no zone, system-level)
    "NCL": "Close - Alarm activation",
    "NOP": "Open - Alarm deactivation",

    # Maintenance Codes - Power and Network
    "NAT": "AC Trouble - Power cut (central on battery)",
    "NAR": "AC Restore - Power restored",
    "NNT": "Network Trouble - Network disconnection",
    "NNR": "Network Restore - Network reconnection",
    "NRP": "Restore Path - Network path restored",

    # Maintenance Codes - Sensor Battery
    "NXT": "Transmitter Low Battery - Sensor battery low",
    "NXR": "Transmitter Battery Restore - Sensor battery OK",
}

# Receiver types
RECEIVER_NULL = "NULL"      # Heartbeat request
RECEIVER_ACK = "ACK"        # Heartbeat/event acknowledgment
RECEIVER_SIA_DCS = "SIA-DCS"  # Event messages

# Constants
LEVEL = "L0"  # Always L0 for alarm systems
HEARTBEAT_SEQUENCE = "0000"  # Heartbeats always use sequence 0000
MIN_EVENT_SEQUENCE = 1  # Event sequences start at 0001
MAX_EVENT_SEQUENCE = 9999  # Event sequences roll over after 9999

# Connection settings
DEFAULT_PORT = 10001  # Standard SIA TCP port
DEFAULT_TIMEOUT = 5.0  # Connection timeout in seconds
ACK_TIMEOUT = 10.0  # ACK wait timeout in seconds
HEARTBEAT_INTERVAL = 600  # Heartbeat interval in seconds (10 minutes)

# Reconnection settings
INITIAL_RECONNECT_DELAY = 1.0  # Initial reconnection delay in seconds
MAX_RECONNECT_DELAY = 60.0  # Maximum reconnection delay in seconds
MAX_RETRY_ATTEMPTS = 3  # Maximum retry attempts for message sending

# Buffer settings
DEFAULT_BUFFER_SIZE = 1000  # Maximum number of buffered messages

"""Constants for SIA Client integration."""

DOMAIN = "sia_client"

# Configuration keys
CONF_HOST = "host"
CONF_PORT = "port"
CONF_DEVICE_ID = "device_id"
CONF_BACKUP_HOST = "backup_host"
CONF_BACKUP_PORT = "backup_port"

# Default values
DEFAULT_PORT = 10015
DEFAULT_HOST = "192.168.1.1"
DEFAULT_BACKUP_HOST = "192.168.2.1"
DEFAULT_BACKUP_PORT = 10015
DEFAULT_DEVICE_ID = 1234
DEFAULT_NAME = "SIA Alarm System"

# Service names
SERVICE_SEND_EVENT = "send_event"

# Event types (from SIA protocol)
EVENT_TYPE_PREFIX = "sia_client"

# State mapping
STATE_DISARMED = "disarmed"
STATE_ARMED_AWAY = "armed_away"
STATE_ARMED_HOME = "armed_home"
STATE_TRIGGERED = "triggered"
STATE_PENDING = "pending"

# Alarm event codes (from core.constants)
EVENT_NBA = "NBA"  # Burglary alarm
EVENT_NCL = "NCL"  # Close/Arm
EVENT_NOP = "NOP"  # Open/Disarm
EVENT_NAT = "NAT"  # AC Trouble
EVENT_NAR = "NAR"  # AC Restore
EVENT_NXT = "NXT"  # Transmitter Low Battery
EVENT_NXR = "NXR"  # Transmitter Battery Restore
EVENT_NNT = "NNT"  # Network Trouble
EVENT_NNR = "NNR"  # Network Restore
EVENT_NRP = "NRP"  # Restore Path

# Advanced configuration options
CONF_HEARTBEAT_INTERVAL = "heartbeat_interval"
CONF_RECONNECT_DELAY = "reconnect_delay"
CONF_BUFFER_SIZE = "buffer_size"
CONF_MAX_FAILURES_BEFORE_FAILOVER = "max_failures_before_failover"
CONF_FAILBACK_CHECK_INTERVAL = "failback_check_interval"
CONF_ACK_TIMEOUT = "ack_timeout"
CONF_FAST_FAILOVER = "fast_failover"
CONF_MONITOR_INTERVAL = "monitor_interval"

# Advanced defaults
DEFAULT_HEARTBEAT_INTERVAL = 60
DEFAULT_RECONNECT_DELAY = 5
DEFAULT_BUFFER_SIZE = 10
DEFAULT_MAX_FAILURES_BEFORE_FAILOVER = 3
DEFAULT_FAILBACK_CHECK_INTERVAL = 300  # 5 minutes in seconds
DEFAULT_ACK_TIMEOUT = 5  # 10 seconds
DEFAULT_FAST_FAILOVER = True  # Enable fast failover by default
DEFAULT_MONITOR_INTERVAL = 5  # Check connection state every 5 seconds

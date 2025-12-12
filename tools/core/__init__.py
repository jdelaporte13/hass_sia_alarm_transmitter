"""Core SIA protocol components.

This package contains the fundamental protocol implementation for SIA DC-03 communication:
- CRC-16-CCITT checksum calculation
- Message building and parsing
- Sequence counter management
- Protocol constants and event codes
- TCP connection management
- Message buffering
- Automatic reconnection
- SIA client orchestrator
"""

__version__ = "2.0.0"

from .buffer import MessageBuffer
from .client import SIAClient, ClientState
from .connection import TCPConnectionManager
from .constants import EVENT_CODES, LF, CR
from .crc import CRCCalculator
from .message import SIAMessage, SIAMessageBuilder, SIAMessageParser
from .reconnection import ReconnectionManager
from .sequence import SequenceCounter

__all__ = [
    "EVENT_CODES",
    "LF",
    "CR",
    "CRCCalculator",
    "SIAMessage",
    "SIAMessageBuilder",
    "SIAMessageParser",
    "SequenceCounter",
    "TCPConnectionManager",
    "MessageBuffer",
    "ReconnectionManager",
    "SIAClient",
    "ClientState",
]

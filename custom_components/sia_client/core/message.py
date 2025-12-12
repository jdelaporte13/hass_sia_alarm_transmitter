"""SIA message dataclass, builder, and parser.

Implements SIA DC-03 message format as specified in:
SPECIFICATION_PROTOCOLE_SIA_SOMFY.md v1.7 Section 3

Message Format:
<LF><CRC><Length>"<Receiver>"<Sequence>L<Level>#<Device>[<Event>]<CR>
"""

from dataclasses import dataclass
from typing import Optional

from .constants import (
    CR,
    HEARTBEAT_SEQUENCE,
    LEVEL,
    LF,
    RECEIVER_ACK,
    RECEIVER_NULL,
    RECEIVER_SIA_DCS,
)
from .crc import CRCCalculator


class InvalidCRCError(Exception):
    """Raised when a message has an invalid CRC checksum."""

    pass


class MalformedMessageError(Exception):
    """Raised when a message does not match the expected SIA format."""

    pass


@dataclass
class SIAMessage:
    """Represents a complete SIA protocol message.

    Attributes:
        receiver: Destination identifier ("NULL", "ACK", "SIA-DCS")
        sequence: Sequence number as integer (0 for heartbeat, 1-9999 for events)
        level: Level identifier (always 0 for alarm systems)
        device_id: Device identifier (0-9999)
        event_code: Event code (e.g., "NBA1", "NCL", or "" for heartbeat)
        zone: Optional zone number extracted from event_code (e.g., 1 from "NBA1")
    """

    receiver: str
    sequence: int
    level: int
    device_id: int
    event_code: str
    zone: Optional[int] = None

    def to_bytes(self, crc_calculator: CRCCalculator) -> bytes:
        """Build complete SIA message with CRC.

        Args:
            crc_calculator: CRCCalculator instance for checksum

        Returns:
            Complete message as bytes ready for transmission

        Examples:
            >>> msg = SIAMessage("NULL", 0, 0, 6652, "")
            >>> calc = CRCCalculator()
            >>> msg.to_bytes(calc)
            b'\\nE0E20013"NULL"0000L0#6652[]\\r'
        """
        # Build event field
        if self.event_code:
            event = f"[#{self.device_id}|{self.event_code}]"
        else:
            event = "[]"

        # Build message body (for CRC and transmission)
        sequence_str = f"{self.sequence:04d}"
        device_str = f"#{self.device_id}"
        body = f'"{self.receiver}"{sequence_str}{LEVEL}{device_str}{event}'

        # Calculate length (number of characters in body)
        length = len(body)
        length_hex = f"{length:04X}"

        # Calculate CRC on body only (NOT including length prefix)
        # CRC-16-IBM is calculated on message body only: '"RECEIVER"SEQNLVL#DEVICE[EVENT]'
        crc = crc_calculator.calculate(body)

        # Build complete message
        complete = f"{crc}{length_hex}{body}"

        # Add delimiters and encode
        return bytes([LF]) + complete.encode("ascii") + bytes([CR])

    @classmethod
    def from_bytes(cls, data: bytes, crc_calculator: CRCCalculator) -> "SIAMessage":
        """Parse SIA message from bytes and validate CRC.

        Args:
            data: Raw message bytes
            crc_calculator: CRCCalculator instance for validation

        Returns:
            Parsed SIAMessage object

        Raises:
            InvalidCRCError: If CRC validation fails
            MalformedMessageError: If message format is invalid

        Examples:
            >>> calc = CRCCalculator()
            >>> data = b'\\nE0E20013"NULL"0000L0#6652[]\\r'
            >>> msg = SIAMessage.from_bytes(data, calc)
            >>> msg.receiver
            'NULL'
            >>> msg.sequence
            0
        """
        # Validate delimiters
        if len(data) < 3:
            raise MalformedMessageError("Message too short")

        if data[0] != LF:
            raise MalformedMessageError("Message must start with LF (0x0A)")

        if data[-1] != CR:
            raise MalformedMessageError("Message must end with CR (0x0D)")

        # Remove delimiters and decode
        try:
            content = data[1:-1].decode("ascii")
        except UnicodeDecodeError as e:
            raise MalformedMessageError(f"Invalid ASCII encoding: {e}")

        # Extract CRC (first 4 characters)
        if len(content) < 4:
            raise MalformedMessageError("Message content too short")

        received_crc = content[:4]

        # Extract Length (next 4 characters)
        if len(content) < 8:
            raise MalformedMessageError("Message missing length field")

        length_hex = content[4:8]

        # Parse length
        try:
            expected_length = int(length_hex, 16)
        except ValueError:
            raise MalformedMessageError(f"Invalid length field: {length_hex}")

        # Extract body (remaining content)
        body = content[8:]

        # Validate length
        if len(body) != expected_length:
            raise MalformedMessageError(
                f"Length mismatch: expected {expected_length}, got {len(body)}"
            )

        # Validate CRC (calculated on body only, NOT including length)
        if not crc_calculator.validate(body, received_crc):
            calculated_crc = crc_calculator.calculate(body)
            raise InvalidCRCError(
                f"CRC mismatch: received {received_crc}, calculated {calculated_crc}"
            )

        # Parse body components
        # Format: "<Receiver>"<Sequence>L<Level>#<Device>[<Event>]

        # Extract receiver (between quotes)
        if not body.startswith('"'):
            raise MalformedMessageError("Receiver must start with quote")

        quote_end = body.find('"', 1)
        if quote_end == -1:
            raise MalformedMessageError("Receiver must end with quote")

        receiver = body[1:quote_end]

        # Extract sequence (4 digits after receiver)
        sequence_start = quote_end + 1
        if len(body) < sequence_start + 4:
            raise MalformedMessageError("Missing sequence field")

        sequence_str = body[sequence_start : sequence_start + 4]
        try:
            sequence = int(sequence_str)
        except ValueError:
            raise MalformedMessageError(f"Invalid sequence: {sequence_str}")

        # Extract level (2 characters: L + digit)
        level_start = sequence_start + 4
        if len(body) < level_start + 2:
            raise MalformedMessageError("Missing level field")

        level_str = body[level_start : level_start + 2]
        if not level_str.startswith("L"):
            raise MalformedMessageError(f"Invalid level format: {level_str}")

        try:
            level = int(level_str[1])
        except ValueError:
            raise MalformedMessageError(f"Invalid level: {level_str}")

        # Extract device (starts with #)
        device_start = level_start + 2
        hash_pos = body.find("#", device_start)
        if hash_pos == -1:
            raise MalformedMessageError("Missing device field")

        bracket_pos = body.find("[", hash_pos)
        if bracket_pos == -1:
            raise MalformedMessageError("Missing event field")

        device_str = body[hash_pos + 1 : bracket_pos]
        try:
            device_id = int(device_str)
        except ValueError:
            raise MalformedMessageError(f"Invalid device ID: {device_str}")

        # Extract event (between brackets)
        if not body.endswith("]"):
            raise MalformedMessageError("Event must end with ]")

        event_content = body[bracket_pos + 1 : -1]

        # Parse event code if present
        event_code = ""
        zone = None
        if event_content:
            # Format: #<DeviceID>|<EventCode>
            pipe_pos = event_content.find("|")
            if pipe_pos == -1:
                raise MalformedMessageError("Invalid event format: missing |")

            event_code = event_content[pipe_pos + 1 :]

            # Extract zone from event code if present (e.g., NBA1 -> zone 1)
            # Zone is at the end of event code (1-3 digits)
            if len(event_code) > 3:  # e.g., NBA1, NBA127
                zone_str = ""
                for i in range(len(event_code) - 1, -1, -1):
                    if event_code[i].isdigit():
                        zone_str = event_code[i] + zone_str
                    else:
                        break
                if zone_str:
                    try:
                        zone = int(zone_str)
                    except ValueError:
                        pass  # Zone extraction failed, leave as None

        return cls(
            receiver=receiver,
            sequence=sequence,
            level=level,
            device_id=device_id,
            event_code=event_code,
            zone=zone,
        )


class SIAMessageBuilder:
    """Builder for constructing SIA protocol messages."""

    def __init__(self, device_id: int, crc_calculator: CRCCalculator):
        """Initialize message builder.

        Args:
            device_id: Device identifier (0-9999)
            crc_calculator: CRCCalculator instance
        """
        self.device_id = device_id
        self.crc_calculator = crc_calculator

    def build_heartbeat_null(self) -> bytes:
        """Build NULL heartbeat request message.

        Returns:
            Complete NULL heartbeat message as bytes

        Examples:
            >>> builder = SIAMessageBuilder(6652, CRCCalculator())
            >>> builder.build_heartbeat_null()
            b'\\nE0E20013"NULL"0000L0#6652[]\\r'
        """
        msg = SIAMessage(
            receiver=RECEIVER_NULL,
            sequence=0,  # Heartbeats always use sequence 0
            level=0,
            device_id=self.device_id,
            event_code="",
        )
        return msg.to_bytes(self.crc_calculator)

    def build_ack(self, sequence: int) -> bytes:
        """Build ACK response message.

        Args:
            sequence: Sequence number to acknowledge

        Returns:
            Complete ACK message as bytes

        Examples:
            >>> builder = SIAMessageBuilder(6652, CRCCalculator())
            >>> builder.build_ack(1)
            b'\\nE5D10012"ACK"0001L0#6652[]\\r'
        """
        msg = SIAMessage(
            receiver=RECEIVER_ACK,
            sequence=sequence,
            level=0,
            device_id=self.device_id,
            event_code="",
        )
        return msg.to_bytes(self.crc_calculator)

    def build_event(self, event_code: str, sequence: int, zone: Optional[int] = None) -> bytes:
        """Build event message with event code.

        Args:
            event_code: Event code (e.g., "NCL", "NOP", "NBA", "NAT")
            sequence: Sequence number (1-9999)
            zone: Optional zone number (1-999) for zone-based events like NBA

        Returns:
            Complete event message as bytes

        Examples:
            >>> builder = SIAMessageBuilder(6652, CRCCalculator())
            >>> builder.build_event("NCL", 1)
            b'\\n45E7001F"SIA-DCS"0001L0#6652[#6652|NCL]\\r'
            >>> builder.build_event("NBA", 1, zone=1)
            b'\\n8C790020"SIA-DCS"0001L0#6652[#6652|NBA1]\\r'
        """
        # Append zone to event code if provided
        if zone is not None:
            full_event_code = f"{event_code}{zone}"
        else:
            full_event_code = event_code

        msg = SIAMessage(
            receiver=RECEIVER_SIA_DCS,
            sequence=sequence,
            level=0,
            device_id=self.device_id,
            event_code=full_event_code,
            zone=zone,
        )
        return msg.to_bytes(self.crc_calculator)


class SIAMessageParser:
    """Parser for validating and extracting information from SIA messages."""

    def __init__(self, crc_calculator: CRCCalculator):
        """Initialize message parser.

        Args:
            crc_calculator: CRCCalculator instance for validation
        """
        self.crc_calculator = crc_calculator

    def parse(self, data: bytes) -> SIAMessage:
        """Parse SIA message and validate CRC.

        Args:
            data: Raw message bytes

        Returns:
            Parsed SIAMessage object

        Raises:
            InvalidCRCError: If CRC validation fails
            MalformedMessageError: If message format is invalid
        """
        return SIAMessage.from_bytes(data, self.crc_calculator)

    def validate_format(self, data: bytes) -> bool:
        """Check if message matches SIA format without full parsing.

        Args:
            data: Raw message bytes

        Returns:
            True if message appears to be valid SIA format

        Examples:
            >>> parser = SIAMessageParser(CRCCalculator())
            >>> parser.validate_format(b'\\nE0E20013"NULL"0000L0#6652[]\\r')
            True
            >>> parser.validate_format(b'invalid')
            False
        """
        try:
            self.parse(data)
            return True
        except (InvalidCRCError, MalformedMessageError):
            return False

"""CRC-16-IBM calculator for SIA protocol messages.

Implements CRC-16-IBM algorithm (also known as CRC-16-ANSI or CRC-16-ARC) as used
in SIA protocol communications.

Algorithm parameters:
- Polynomial: 0x8005 (reversed: 0xA001)
- Initial value: 0x0000
- Reflected: True (LSB first, bit-reversed)
- XOR Out: 0x0000

IMPORTANT: The CRC is calculated ONLY on the message body (from opening quote
to closing bracket), NOT including the length prefix.

Message structure: <LF><CRC><Length><Body><CR>
CRC input: <Body> only
Example: CRC for '"NULL"0000L0#6652[]' = E0E2
"""


class CRCCalculator:
    """Calculate CRC-16-IBM checksums for SIA protocol messages."""

    POLYNOMIAL = 0xA001  # Reversed polynomial for reflected CRC-16-IBM

    def calculate(self, message: str) -> str:
        """Calculate CRC-16-IBM checksum for a message body.

        The CRC is calculated using CRC-16-IBM algorithm (polynomial 0x8005,
        reflected/LSB first) on the message BODY only, excluding the length prefix.

        Args:
            message: The message body to calculate CRC for.
                    This should be from the opening quote to the closing bracket.
                    Example: '"NULL"0000L0#6652[]'

        Returns:
            CRC as a 4-character uppercase hexadecimal string.
            Example: "E0E2"

        Examples:
            >>> calc = CRCCalculator()
            >>> calc.calculate('"NULL"0000L0#6652[]')
            'E0E2'
            >>> calc.calculate('"ACK"0000L0#6652[]')
            '2080'
            >>> calc.calculate('"SIA-DCS"0001L0#6652[#6652|NRP]')
            '80BF'
        """
        crc = 0x0000

        # Process each byte of the ASCII-encoded message
        for byte in message.encode("ascii"):
            # XOR byte into lower 8 bits of CRC (reflected)
            crc ^= byte

            # Process 8 bits (LSB first)
            for _ in range(8):
                if crc & 0x0001:  # Check if LSB is set
                    crc = (crc >> 1) ^ self.POLYNOMIAL
                else:
                    crc = crc >> 1

        # Return as 4-character uppercase hex string
        return f"{crc:04X}"

    def validate(self, message: str, expected_crc: str) -> bool:
        """Validate that a message has the correct CRC.

        Args:
            message: The message body (from opening quote to closing bracket)
            expected_crc: The expected CRC as 4-char hex string

        Returns:
            True if CRC matches, False otherwise

        Examples:
            >>> calc = CRCCalculator()
            >>> calc.validate('"NULL"0000L0#6652[]', 'E0E2')
            True
            >>> calc.validate('"NULL"0000L0#6652[]', 'FFFF')
            False
        """
        calculated = self.calculate(message)
        return calculated.upper() == expected_crc.upper()

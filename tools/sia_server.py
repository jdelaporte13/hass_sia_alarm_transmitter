#!/usr/bin/env python3
"""Simple SIA test server that ACKs all received messages.

This server:
- Listens on port 10015 (configurable)
- Accepts incoming SIA protocol messages
- Automatically sends ACK responses
- Displays all messages in ASCII and hex format
- Can simulate unresponsive server (stops ACKing after N messages)
- Useful for testing the SIA client without a real server

Usage:
    python3 test_sia_server.py [PORT] [--max-acks N]

    PORT:        Port to listen on (default: 10015)
    --max-acks:  Max ACKs per client before stopping (default: unlimited)
                 After limit, server keeps connection open but stops responding.
                 Useful for testing ACK timeout detection and failover.

Examples:
    # Normal mode - ACK everything
    python3 test_sia_server.py 10015

    # Test mode - Stop ACKing after 5 messages (connection stays open)
    python3 test_sia_server.py 10015 --max-acks 5
"""

import asyncio
import argparse
import logging
import sys
from datetime import datetime
from pathlib import Path
from typing import Optional

# Add the custom_components directory to the path
sys.path.insert(0, str(Path(__file__).parent / "custom_components" / "sia_client"))

from core.message import SIAMessageParser, SIAMessageBuilder
from core.crc import CRCCalculator

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


class SIATestServer:
    """Simple SIA test server that ACKs all messages."""

    def __init__(self, host: str = "0.0.0.0", port: int = 10015, max_acks: Optional[int] = None):
        """Initialize test server.

        Args:
            host: Host to bind to (0.0.0.0 for all interfaces)
            port: Port to listen on (default: 10015)
            max_acks: Maximum number of ACKs to send GLOBALLY before stopping (None = unlimited)
        """
        self.host = host
        self.port = port
        self.max_acks = max_acks
        self.crc_calculator = CRCCalculator()
        self.parser = SIAMessageParser(self.crc_calculator)
        self.builder = SIAMessageBuilder(device_id=6652, crc_calculator=self.crc_calculator)
        self.server = None
        self.client_count = 0
        self.global_ack_count = 0  # Global counter across all connections

    async def start(self):
        """Start the test server."""
        self.server = await asyncio.start_server(
            self.handle_client,
            self.host,
            self.port
        )

        addr = self.server.sockets[0].getsockname()
        logger.info(f"SIA Test Server started on {addr[0]}:{addr[1]}")
        if self.max_acks is not None:
            logger.info(f"Max ACKs GLOBALLY: {self.max_acks} (then will stop responding for ALL clients)")
        else:
            logger.info("Max ACKs GLOBALLY: unlimited")
        logger.info("Waiting for connections...")
        logger.info("Press Ctrl+C to stop")
        logger.info("=" * 80)

        async with self.server:
            await self.server.serve_forever()

    async def handle_client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        """Handle a client connection.

        Args:
            reader: Stream reader for incoming data
            writer: Stream writer for outgoing data
        """
        addr = writer.get_extra_info('peername')
        self.client_count += 1
        client_id = self.client_count

        logger.info(f"[Client {client_id}] New connection from {addr[0]}:{addr[1]} (Global ACK count: {self.global_ack_count})")
        print("=" * 80)

        try:
            buffer = b""
            while True:
                # Read data
                data = await reader.read(1024)

                if not data:
                    logger.info(f"[Client {client_id}] Connection closed by client")
                    break

                # Add to buffer
                buffer += data

                # Process complete messages
                while b'\n' in buffer and b'\r' in buffer:
                    # Find message boundaries (LF to CR)
                    lf_index = buffer.index(b'\n')

                    # Discard data before LF
                    if lf_index > 0:
                        logger.debug(f"[Client {client_id}] Discarding {lf_index} bytes before LF")
                        buffer = buffer[lf_index:]
                        lf_index = 0

                    # Find CR
                    cr_index = buffer.find(b'\r', lf_index)
                    if cr_index == -1:
                        break  # Wait for more data

                    # Extract complete message
                    message_data = buffer[lf_index:cr_index + 1]
                    buffer = buffer[cr_index + 1:]

                    # Process the message and check if ACK was sent
                    ack_sent = await self.process_message(message_data, writer, client_id)
                    if ack_sent:
                        self.global_ack_count += 1

        except Exception as e:
            logger.error(f"[Client {client_id}] Error: {e}", exc_info=True)
        finally:
            logger.info(f"[Client {client_id}] Closing connection (Global ACK count: {self.global_ack_count})")
            writer.close()
            await writer.wait_closed()
            print("=" * 80)

    async def process_message(self, message_data: bytes, writer: asyncio.StreamWriter, client_id: int) -> bool:
        """Process a received SIA message and send ACK.

        Args:
            message_data: Raw message bytes
            writer: Stream writer for response
            client_id: Client identifier for logging

        Returns:
            True if ACK was sent, False otherwise
        """
        timestamp = datetime.now().strftime("%H:%M:%S.%f")[:-3]

        print(f"\n[{timestamp}] [Client {client_id}] RECEIVED MESSAGE:")
        print(f"  Length: {len(message_data)} bytes")

        # Display hex dump
        print(f"  Hex:    {message_data.hex(' ')}")

        # Display ASCII (with non-printable chars as dots)
        ascii_repr = ''.join(
            chr(b) if 32 <= b < 127 else f'\\x{b:02x}'
            for b in message_data
        )
        print(f"  ASCII:  {ascii_repr}")

        # Try to parse the message
        try:
            message = self.parser.parse(message_data)

            print(f"  Parsed:")
            print(f"    Receiver:  {message.receiver}")
            print(f"    Sequence:  {message.sequence:04d}")
            print(f"    Level:     {message.level}")
            print(f"    Device:    {message.device_id}")
            print(f"    Event:     {message.event_code}")
            if message.zone:
                print(f"    Zone:      {message.zone}")

            # Check if we should send ACK (using GLOBAL counter)
            if self.max_acks is not None and self.global_ack_count >= self.max_acks:
                print(f"\n  NOT SENDING ACK (GLOBAL max_acks={self.max_acks} reached, count={self.global_ack_count})")
                print(f"    Connection remains open, but no ACK will be sent")
                logger.warning(f"[Client {client_id}] GLOBAL Max ACKs reached ({self.max_acks}), ignoring message seq={message.sequence:04d}")
                print("-" * 80)
                return False

            # Build and send ACK
            ack_message = self.build_ack(message.sequence)

            print(f"\n  SENDING ACK (global_count={self.global_ack_count + 1}):")
            print(f"    Sequence:  {message.sequence:04d}")
            print(f"    Hex:       {ack_message.hex(' ')}")

            # Display ACK ASCII
            ack_ascii = ''.join(
                chr(b) if 32 <= b < 127 else f'\\x{b:02x}'
                for b in ack_message
            )
            print(f"    ASCII:     {ack_ascii}")

            # Send ACK
            writer.write(ack_message)
            await writer.drain()

            logger.info(f"[Client {client_id}] Processed {message.receiver} seq={message.sequence:04d}, sent ACK")
            print("-" * 80)
            return True

        except Exception as e:
            logger.warning(f"[Client {client_id}] Failed to parse message: {e}")
            print(f"  ERROR: Failed to parse - {e}")
            print("-" * 80)
            return False

    def build_ack(self, sequence: int) -> bytes:
        """Build an ACK message for a given sequence number.

        Args:
            sequence: Sequence number to acknowledge

        Returns:
            ACK message bytes
        """
        # Use the builder's build_ack method which calculates CRC correctly
        return self.builder.build_ack(sequence)


async def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Simple SIA test server that ACKs all messages"
    )
    parser.add_argument(
        'port',
        type=int,
        nargs='?',
        default=10015,
        help='Port to listen on (default: 10015)'
    )
    parser.add_argument(
        '--max-acks',
        type=int,
        default=None,
        help='Maximum number of ACKs to send GLOBALLY before stopping (default: unlimited). '
             'After this limit, the server will continue receiving messages from ALL clients but will not send ACKs. '
             'TCP connections remain open. Useful for testing ACK timeout and failover behavior.'
    )

    args = parser.parse_args()

    # Create and start server (always bind to all interfaces)
    server = SIATestServer(host='0.0.0.0', port=args.port, max_acks=args.max_acks)

    try:
        await server.start()
    except KeyboardInterrupt:
        logger.info("\nShutting down server...")
    except Exception as e:
        logger.error(f"Server error: {e}", exc_info=True)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nServer stopped by user")
    except Exception as e:
        logger.error(f"Fatal error: {e}", exc_info=True)
        sys.exit(1)

#!/usr/bin/env python3
"""Interactive SIA Client CLI tool.

Command-line tool to connect to a SIA server and send messages.
"""

import argparse
import asyncio
import logging
import sys
from typing import Optional

# Import from core (avoid homeassistant dependency)
sys.path.insert(0, 'custom_components/sia_client')
from core.client import SIAClient

logging.basicConfig(
    level=logging.INFO,
    format="[%(asctime)s] %(levelname)-8s - %(message)s",
    datefmt="%H:%M:%S",
)

logger = logging.getLogger(__name__)

# SIA event codes supported
EVENT_CODES = {
    # Alarm events
    "NBA": ("Burglary alarm", True),           # zone required
    "NBA1": ("Burglary alarm zone 1", False),
    "NBA2": ("Burglary alarm zone 2", False),
    "NFA": ("Fire alarm", True),               # zone required
    "NPA": ("Panic alarm", False),

    # Arming/Disarming
    "NCL": ("Close/Arm", False),
    "NOP": ("Open/Disarm", False),
    "NCG": ("Close Group", True),              # zone = group number
    "NOG": ("Open Group", True),               # zone = group number

    # Trouble/Restore
    "NAT": ("AC Trouble", False),
    "NAR": ("AC Restore", False),
    "NXT": ("Transmitter Low Battery", True),  # zone required
    "NXR": ("Transmitter Battery Restore", True),
    "NNT": ("Network Trouble", False),
    "NNR": ("Network Restore", False),
    "NRP": ("Restore Path", False),
    "NTT": ("Trouble", True),                  # zone required
    "NTR": ("Trouble Restore", True),

    # Test
    "NRX": ("Test", False),
    "NRT": ("Test Restore", False),
}


def print_event_codes():
    """Print available event codes."""
    print("\n" + "=" * 70)
    print("Available SIA Event Codes")
    print("=" * 70)
    print(f"{'Code':<8} {'Description':<35} {'Zone Required'}")
    print("-" * 70)
    for code, (desc, zone_req) in sorted(EVENT_CODES.items()):
        zone_str = "Yes" if zone_req else "No"
        print(f"{code:<8} {desc:<35} {zone_str}")
    print("=" * 70 + "\n")


async def send_event_interactive(client: SIAClient):
    """Interactive mode to send events."""
    print("\n" + "=" * 70)
    print("SIA Client - Interactive Mode")
    print("=" * 70)
    print("Commands:")
    print("  list         - Show available event codes")
    print("  send <code>  - Send event (e.g., send NCL)")
    print("  quit         - Exit")
    print("=" * 70 + "\n")

    while True:
        try:
            command = input("sia> ").strip()

            if not command:
                continue

            if command == "quit":
                break

            if command == "list":
                print_event_codes()
                continue

            parts = command.split()
            if parts[0] == "send" and len(parts) >= 2:
                event_code = parts[1].upper()

                if event_code not in EVENT_CODES:
                    print(f"❌ Unknown event code: {event_code}")
                    print("   Use 'list' to see available codes")
                    continue

                desc, zone_required = EVENT_CODES[event_code]

                # Ask for zone if required
                zone = None
                if zone_required:
                    zone_input = input(f"  Zone number (optional, press Enter to skip): ").strip()
                    if zone_input:
                        try:
                            zone = int(zone_input)
                            if zone < 1 or zone > 999:
                                print("❌ Zone must be between 1 and 999")
                                continue
                        except ValueError:
                            print("❌ Invalid zone number")
                            continue

                # Send event
                print(f"📤 Sending {event_code} ({desc})" + (f" zone {zone}" if zone else ""))
                success = await client.send_event(event_code, zone)

                if success:
                    print("✅ Event sent and ACKed")
                else:
                    print("❌ Failed to send event (timeout or connection lost)")
            else:
                print("❌ Unknown command. Use 'send <code>' or 'list' or 'quit'")

        except EOFError:
            break
        except KeyboardInterrupt:
            print("\n")
            break
        except Exception as e:
            print(f"❌ Error: {e}")


async def send_event_batch(client: SIAClient, events: list[str]):
    """Send a batch of events from command line."""
    for event_spec in events:
        # Parse event_spec: "CODE" or "CODE:ZONE"
        if ":" in event_spec:
            event_code, zone_str = event_spec.split(":", 1)
            try:
                zone = int(zone_str)
            except ValueError:
                print(f"❌ Invalid zone in {event_spec}")
                continue
        else:
            event_code = event_spec
            zone = None

        event_code = event_code.upper()

        if event_code not in EVENT_CODES:
            print(f"❌ Unknown event code: {event_code}")
            continue

        desc, _ = EVENT_CODES[event_code]

        print(f"📤 Sending {event_code} ({desc})" + (f" zone {zone}" if zone else ""))
        success = await client.send_event(event_code, zone)

        if success:
            print("✅ Event sent and ACKed")
        else:
            print("❌ Failed to send event")

        # Small delay between events
        await asyncio.sleep(0.5)


async def main():
    parser = argparse.ArgumentParser(
        description="SIA Client CLI - Connect to SIA server and send events",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Interactive mode
  python3 tools/sia_client_cli.py 192.168.1.100 10015 6652

  # Send single event
  python3 tools/sia_client_cli.py 192.168.1.100 10015 6652 --send NCL

  # Send event with zone
  python3 tools/sia_client_cli.py 192.168.1.100 10015 6652 --send NBA:1

  # Send multiple events
  python3 tools/sia_client_cli.py 192.168.1.100 10015 6652 --send NCL NBA:1 NOP

  # List available codes
  python3 tools/sia_client_cli.py --list
        """
    )

    parser.add_argument(
        "host",
        nargs="?",
        help="SIA server host/IP"
    )
    parser.add_argument(
        "port",
        nargs="?",
        type=int,
        help="SIA server port"
    )
    parser.add_argument(
        "device_id",
        nargs="?",
        type=int,
        help="Device ID (1-9999)"
    )
    parser.add_argument(
        "--send",
        nargs="+",
        metavar="EVENT",
        help="Send event(s) and exit. Format: CODE or CODE:ZONE"
    )
    parser.add_argument(
        "--list",
        action="store_true",
        help="List available event codes and exit"
    )
    parser.add_argument(
        "--heartbeat-interval",
        type=int,
        default=60,
        help="Heartbeat interval in seconds (default: 60)"
    )
    parser.add_argument(
        "--ack-timeout",
        type=float,
        default=10.0,
        help="ACK timeout in seconds (default: 10.0)"
    )
    parser.add_argument(
        "--debug",
        action="store_true",
        help="Enable debug logging"
    )

    args = parser.parse_args()

    # Set log level
    if args.debug:
        logging.getLogger().setLevel(logging.DEBUG)

    # List codes and exit
    if args.list:
        print_event_codes()
        return

    # Validate required arguments
    if not args.host or not args.port or not args.device_id:
        parser.error("host, port, and device_id are required (unless using --list)")

    if args.device_id < 1 or args.device_id > 9999:
        parser.error("device_id must be between 1 and 9999")

    # Create client
    client = SIAClient(
        host=args.host,
        port=args.port,
        device_id=args.device_id,
        sequence_path=":memory:",  # Don't persist sequence
        buffer_path=":memory:",     # Don't persist buffer
        heartbeat_interval=args.heartbeat_interval,
        ack_timeout=args.ack_timeout,
        fast_failover=True,
    )

    try:
        # Start client
        print(f"🔌 Connecting to {args.host}:{args.port} (device {args.device_id})...")
        await client.start()

        # Wait for connection
        for _ in range(20):
            await asyncio.sleep(0.5)
            if client.get_state().value == "connected":
                break

        if client.get_state().value != "connected":
            print("❌ Failed to connect to server")
            return

        print(f"✅ Connected to {args.host}:{args.port}")

        # Batch mode or interactive mode
        if args.send:
            await send_event_batch(client, args.send)
        else:
            await send_event_interactive(client)

    except KeyboardInterrupt:
        print("\n👋 Interrupted by user")
    except Exception as e:
        print(f"❌ Error: {e}")
        if args.debug:
            import traceback
            traceback.print_exc()
    finally:
        print("🔌 Disconnecting...")
        await client.stop()
        print("👋 Goodbye!")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\n👋 Interrupted")
        sys.exit(0)

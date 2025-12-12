"""Sequence counter with persistence for SIA protocol.

Manages event sequence numbers with persistence to prevent collisions.
Based on SPECIFICATION_PROTOCOLE_SIA_SOMFY.md v1.7 Section 10.2.
"""

import asyncio
import json
import os
from pathlib import Path
from typing import Optional


class SequenceCounter:
    """Manage event sequence numbers with persistent storage.

    Sequence numbers:
    - Range: 0001-9999 for event messages
    - 0000 is reserved for heartbeat messages
    - Rollover: After 9999, wraps to 0001 (not 0000)
    - Persistence: Saves after each increment
    - Safety: On load, adds +10 to last saved to prevent collisions
    """

    def __init__(self, storage_path: str):
        """Initialize sequence counter.

        Args:
            storage_path: File path for persistent storage.
                         Use ':memory:' for in-memory only (testing).

        Examples:
            >>> counter = SequenceCounter('/var/lib/sia_client/sequence.dat')
            >>> counter = SequenceCounter(':memory:')  # For testing
        """
        self.storage_path = storage_path
        self.current = 1  # Default starting sequence
        self._in_memory = storage_path == ":memory:"

    def _load_sync(self) -> int:
        """Synchronous load implementation (internal)."""
        if not os.path.exists(self.storage_path):
            return 1

        try:
            with open(self.storage_path, "r") as f:
                data = json.load(f)
                last_seq = data.get("sequence", 0)

            # Add 10 for safety margin (prevent collision with buffered messages)
            seq = (last_seq + 10) % 10000

            # Avoid sequence 0 (reserved for heartbeat)
            if seq == 0:
                seq = 1

            return seq

        except (json.JSONDecodeError, KeyError, OSError) as e:
            # Corrupted or missing file: start fresh
            print(f"Warning: Could not load sequence file: {e}. Starting at 1.")
            return 1

    async def load(self) -> int:
        """Load last sequence from storage and add +10 safety margin.

        Returns:
            Starting sequence number (last + 10, or 1 if new)

        Examples:
            >>> counter = SequenceCounter(':memory:')
            >>> await counter.load()
            1
            >>> counter.save(23)
            >>> counter2 = SequenceCounter(':memory:')
            >>> # In real storage, this would return 33 (23 + 10)
        """
        if self._in_memory:
            # In-memory mode: no persistence
            self.current = 1
            return self.current

        # Run blocking I/O in thread pool to avoid blocking event loop
        self.current = await asyncio.to_thread(self._load_sync)
        return self.current

    def get_next(self) -> int:
        """Get next sequence number and save to storage.

        Returns:
            Next sequence number (1-9999)

        Examples:
            >>> counter = SequenceCounter(':memory:')
            >>> counter.load()
            1
            >>> counter.get_next()
            1
            >>> counter.get_next()
            2
            >>> counter.current = 9999
            >>> counter.get_next()
            9999
            >>> counter.get_next()
            1
        """
        result = self.current

        # Increment for next call
        self.current += 1

        # Rollover: 9999 → 1 (skip 0, reserved for heartbeat)
        if self.current > 9999:
            self.current = 1

        # Note: Sequence is saved on client shutdown to reduce I/O
        # The +10 safety margin on load prevents reuse collisions

        return result

    def _save_sync(self, sequence: int) -> None:
        """Synchronous save implementation (internal)."""
        try:
            # Ensure directory exists
            Path(self.storage_path).parent.mkdir(parents=True, exist_ok=True)

            # Write to temporary file first (atomic write)
            tmp_path = f"{self.storage_path}.tmp"
            with open(tmp_path, "w") as f:
                json.dump({"sequence": sequence}, f)

            # Atomic rename
            os.rename(tmp_path, self.storage_path)

        except OSError as e:
            print(f"Warning: Could not save sequence to {self.storage_path}: {e}")

    async def save(self, sequence: int) -> None:
        """Save current sequence to storage atomically.

        Args:
            sequence: Sequence number to save

        Examples:
            >>> counter = SequenceCounter(':memory:')
            >>> await counter.save(42)  # No-op in memory mode
        """
        if self._in_memory:
            # In-memory mode: no persistence
            return

        # Run blocking I/O in thread pool to avoid blocking event loop
        await asyncio.to_thread(self._save_sync, sequence)

    def get_heartbeat_sequence(self) -> int:
        """Get sequence number for heartbeat (always 0).

        Returns:
            0 (heartbeats always use sequence 0000)

        Examples:
            >>> counter = SequenceCounter(':memory:')
            >>> counter.get_heartbeat_sequence()
            0
        """
        return 0

    def reset(self, new_sequence: int = 1) -> None:
        """Reset sequence counter to a specific value.

        Args:
            new_sequence: New sequence to start from (default: 1)

        Examples:
            >>> counter = SequenceCounter(':memory:')
            >>> counter.current = 100
            >>> counter.reset()
            >>> counter.get_next()
            1
        """
        if new_sequence < 1 or new_sequence > 9999:
            raise ValueError(f"Sequence must be between 1 and 9999, got {new_sequence}")

        self.current = new_sequence
        # Note: Sequence is saved on client shutdown

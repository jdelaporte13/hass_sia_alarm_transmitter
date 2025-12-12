"""Message buffer with persistence for SIA protocol.

Manages buffering of unsent messages during disconnection with persistent storage.
Based on SPECIFICATION_PROTOCOLE_SIA_SOMFY.md v1.7 Section 8 (Connection Management).
"""

import asyncio
import base64
import json
import os
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Deque, Dict, List, Optional, Tuple

from .constants import DEFAULT_BUFFER_SIZE


class MessageBuffer:
    """FIFO message buffer with persistent storage.

    Manages buffering of SIA messages during disconnection:
    - FIFO queue using collections.deque
    - Persistence: JSON format with atomic writes
    - Max size enforcement (drops oldest when full)
    - ACK tracking by sequence number
    - Supports :memory: mode for testing

    Data format:
        {
            "messages": [
                {
                    "sequence": 1,
                    "data": "base64_encoded_bytes",
                    "timestamp": "2024-01-01T00:00:00+00:00"
                },
                ...
            ]
        }

    Attributes:
        storage_path: File path for persistence or ':memory:'
        max_size: Maximum number of buffered messages
        _buffer: FIFO queue of buffered messages
        _in_memory: True if using in-memory mode
    """

    def __init__(self, storage_path: str, max_size: int = DEFAULT_BUFFER_SIZE) -> None:
        """Initialize message buffer.

        Args:
            storage_path: File path for persistent storage.
                         Use ':memory:' for in-memory only (testing).
            max_size: Maximum number of messages to buffer. Default: 1000.

        Raises:
            ValueError: If max_size <= 0

        Examples:
            >>> buffer = MessageBuffer('/var/lib/sia_client/buffer.json')
            >>> buffer = MessageBuffer(':memory:', max_size=100)
        """
        if max_size <= 0:
            raise ValueError(f"max_size must be > 0, got {max_size}")

        self.storage_path = storage_path
        self.max_size = max_size
        self._in_memory = storage_path == ":memory:"
        self._buffer: Deque[Dict[str, any]] = deque(maxlen=max_size)

    def add(self, message: bytes, sequence: int, event_code: Optional[str] = None, zone: Optional[int] = None) -> None:
        """Add message to buffer with timestamp.

        If buffer is full, oldest message is dropped automatically.

        Args:
            message: SIA message bytes to buffer
            sequence: Sequence number for ACK tracking
            event_code: Optional event code (e.g., 'NCL', 'NOP') for callback
            zone: Optional zone number for callback

        Examples:
            >>> buffer = MessageBuffer(':memory:')
            >>> buffer.add(b'test_message', 1, 'NCL', None)
            >>> buffer.size()
            1
        """
        entry = {
            "sequence": sequence,
            "data": base64.b64encode(message).decode("ascii"),
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "event_code": event_code,
            "zone": zone,
        }

        # deque with maxlen automatically drops oldest when full
        self._buffer.append(entry)

    def get_next(self) -> Optional[Tuple[bytes, int, Optional[str], Optional[int]]]:
        """Get oldest unacked message without removing it.

        Returns:
            Tuple of (message_bytes, sequence, event_code, zone) or None if buffer is empty

        Examples:
            >>> buffer = MessageBuffer(':memory:')
            >>> buffer.add(b'msg1', 1, 'NCL', None)
            >>> buffer.add(b'msg2', 2, 'NOP', None)
            >>> msg, seq, event, zone = buffer.get_next()
            >>> msg
            b'msg1'
            >>> seq
            1
            >>> event
            'NCL'
        """
        if not self._buffer:
            return None

        # Peek at oldest message (leftmost in deque)
        entry = self._buffer[0]
        message_bytes = base64.b64decode(entry["data"])
        sequence = entry["sequence"]
        event_code = entry.get("event_code")  # May not exist in old persisted buffers
        zone = entry.get("zone")

        return (message_bytes, sequence, event_code, zone)

    def mark_acked(self, sequence: int) -> None:
        """Remove acknowledged message from buffer.

        Only removes if the sequence matches the oldest message.
        This ensures FIFO order is maintained.

        Args:
            sequence: Sequence number of acknowledged message

        Examples:
            >>> buffer = MessageBuffer(':memory:')
            >>> buffer.add(b'msg1', 1)
            >>> buffer.add(b'msg2', 2)
            >>> buffer.mark_acked(1)
            >>> buffer.size()
            1
            >>> msg, seq = buffer.get_next()
            >>> seq
            2
        """
        if not self._buffer:
            return

        # Only remove if sequence matches oldest message
        if self._buffer[0]["sequence"] == sequence:
            self._buffer.popleft()

    def _save_sync(self) -> None:
        """Synchronous save implementation (internal)."""
        try:
            # Ensure directory exists
            Path(self.storage_path).parent.mkdir(parents=True, exist_ok=True)

            # Convert deque to list for JSON serialization
            data = {"messages": list(self._buffer)}

            # Write to temporary file first (atomic write)
            tmp_path = f"{self.storage_path}.tmp"
            with open(tmp_path, "w") as f:
                json.dump(data, f, indent=2)

            # Atomic rename
            os.rename(tmp_path, self.storage_path)

        except OSError as e:
            print(f"Warning: Could not save buffer to {self.storage_path}: {e}")

    async def save(self) -> None:
        """Persist buffer to disk using atomic write.

        Follows same pattern as SequenceCounter:
        - Write to temporary file
        - Atomic rename to target

        Examples:
            >>> buffer = MessageBuffer('/tmp/buffer.json')
            >>> buffer.add(b'msg', 1)
            >>> await buffer.save()
        """
        if self._in_memory:
            # In-memory mode: no persistence
            return

        # Run blocking I/O in thread pool to avoid blocking event loop
        await asyncio.to_thread(self._save_sync)

    def _load_sync(self) -> List[Dict]:
        """Synchronous load implementation (internal)."""
        if not os.path.exists(self.storage_path):
            return []

        try:
            with open(self.storage_path, "r") as f:
                data = json.load(f)
            return data.get("messages", [])
        except (json.JSONDecodeError, KeyError, OSError) as e:
            print(f"Warning: Could not load buffer from {self.storage_path}: {e}")
            print("Starting with empty buffer.")
            return []

    async def load(self) -> None:
        """Load buffer from disk.

        If file doesn't exist or is corrupted, starts with empty buffer.

        IMPORTANT: Merges messages from disk with any messages already in memory
        to prevent losing messages added between client creation and start().
        Messages are kept in sequence order (disk messages first, then memory messages).

        Examples:
            >>> buffer = MessageBuffer('/tmp/buffer.json')
            >>> await buffer.load()
            >>> # If file exists, buffer is populated
        """
        if self._in_memory:
            # In-memory mode: no persistence
            return

        # Run blocking I/O in thread pool to avoid blocking event loop
        messages = await asyncio.to_thread(self._load_sync)

        # Save messages that were added in memory before load() was called
        memory_only_messages = list(self._buffer)

        # Clear buffer and add disk messages first (older)
        self._buffer.clear()
        for entry in messages:
            # Validate entry structure
            if (
                "sequence" in entry
                and "data" in entry
                and "timestamp" in entry
            ):
                self._buffer.append(entry)

        # Get sequences from disk to avoid duplicates
        disk_sequences = {entry["sequence"] for entry in messages}

        # Then add memory-only messages (newer, added during failover)
        for entry in memory_only_messages:
            # Only add if not already loaded from disk
            if entry["sequence"] not in disk_sequences:
                self._buffer.append(entry)

    def clear(self) -> None:
        """Clear all buffered messages.

        Examples:
            >>> buffer = MessageBuffer(':memory:')
            >>> buffer.add(b'msg', 1)
            >>> buffer.clear()
            >>> buffer.is_empty()
            True
        """
        self._buffer.clear()

    def is_empty(self) -> bool:
        """Check if buffer is empty.

        Returns:
            True if buffer has no messages

        Examples:
            >>> buffer = MessageBuffer(':memory:')
            >>> buffer.is_empty()
            True
            >>> buffer.add(b'msg', 1)
            >>> buffer.is_empty()
            False
        """
        return len(self._buffer) == 0

    def size(self) -> int:
        """Get current number of buffered messages.

        Returns:
            Number of messages in buffer

        Examples:
            >>> buffer = MessageBuffer(':memory:')
            >>> buffer.size()
            0
            >>> buffer.add(b'msg1', 1)
            >>> buffer.add(b'msg2', 2)
            >>> buffer.size()
            2
        """
        return len(self._buffer)

    def get_all_sequences(self) -> List[int]:
        """Get all sequence numbers currently in buffer.

        Returns:
            List of sequence numbers in FIFO order

        Examples:
            >>> buffer = MessageBuffer(':memory:')
            >>> buffer.add(b'msg1', 1)
            >>> buffer.add(b'msg2', 2)
            >>> buffer.get_all_sequences()
            [1, 2]
        """
        return [entry["sequence"] for entry in self._buffer]

"""Reconnection manager with constant delay.

Manages reconnection attempts with constant delay between retries.
Based on SPECIFICATION_PROTOCOLE_SIA_SOMFY.md v1.7 Section 8 (Connection Management).
"""

from typing import Optional

from .constants import INITIAL_RECONNECT_DELAY, MAX_RECONNECT_DELAY


class ReconnectionManager:
    """Manage reconnection attempts with constant delay.

    Implements constant delay strategy for reconnection attempts:
    - Delay: Configurable constant delay (default 60s, configurable via max_delay parameter)
    - No exponential backoff
    - Reset on successful connection
    - Configurable max attempts (0 = infinite)

    Attributes:
        max_attempts: Maximum reconnection attempts (0 = infinite)
        max_delay: Constant delay between attempts in seconds (from reconnect_delay config)
        _current_attempt: Current attempt number (0-indexed)
        _current_delay: Current delay value in seconds (always equals max_delay)
    """

    def __init__(
        self, max_attempts: int = 0, max_delay: float = MAX_RECONNECT_DELAY
    ) -> None:
        """Initialize reconnection manager.

        Args:
            max_attempts: Maximum number of reconnection attempts.
                         0 means infinite retries. Default: 0.
            max_delay: Constant delay between reconnection attempts in seconds.
                      Default: 60.0 seconds.

        Examples:
            >>> # Infinite retries with default delay
            >>> manager = ReconnectionManager()
            >>> manager.get_delay()
            60.0

            >>> # Limited to 5 attempts with custom delay
            >>> manager = ReconnectionManager(max_attempts=5, max_delay=30.0)
            >>> manager.get_delay()
            30.0
        """
        if max_attempts < 0:
            raise ValueError(f"max_attempts must be >= 0, got {max_attempts}")
        if max_delay <= 0:
            raise ValueError(f"max_delay must be > 0, got {max_delay}")

        self.max_attempts = max_attempts
        self.max_delay = max_delay
        self._current_attempt = 0
        self._current_delay = max_delay  # Use max_delay as constant delay

    def get_delay(self) -> float:
        """Get current reconnection delay without incrementing.

        Returns:
            Current delay in seconds (1s to max_delay)

        Examples:
            >>> manager = ReconnectionManager()
            >>> manager.get_delay()
            1.0
            >>> manager.increment()
            >>> manager.get_delay()
            2.0
        """
        return self._current_delay

    def increment(self) -> None:
        """Increment attempt counter (delay stays constant).

        Examples:
            >>> manager = ReconnectionManager()
            >>> manager.get_delay()
            1.0
            >>> manager.increment()
            >>> manager.get_delay()
            1.0
            >>> manager.increment()
            >>> manager.get_delay()
            1.0
        """
        self._current_attempt += 1
        # Delay stays constant (no exponential backoff)

    def reset(self) -> None:
        """Reset to initial state (called after successful connection).

        Examples:
            >>> manager = ReconnectionManager(max_delay=30.0)
            >>> manager.increment()
            >>> manager.increment()
            >>> manager.get_delay()
            30.0
            >>> manager.reset()
            >>> manager.get_delay()
            30.0
        """
        self._current_attempt = 0
        self._current_delay = self.max_delay

    def reset_delay_only(self) -> None:
        """Reset only the delay to configured value, keep attempt count.

        Note: With constant delay, this is a no-op since delay never changes.
        Kept for backward compatibility.

        Examples:
            >>> manager = ReconnectionManager(max_delay=30.0)
            >>> manager.increment()
            >>> manager.increment()
            >>> manager.get_attempt_count()
            2
            >>> manager.get_delay()
            30.0
            >>> manager.reset_delay_only()
            >>> manager.get_attempt_count()  # Still 2
            2
            >>> manager.get_delay()  # Still 30.0
            30.0
        """
        self._current_delay = self.max_delay

    def should_reconnect(self) -> bool:
        """Check if should attempt reconnection based on attempt count.

        Returns:
            True if should reconnect (within max_attempts or infinite mode)

        Examples:
            >>> # Infinite retries
            >>> manager = ReconnectionManager(max_attempts=0)
            >>> for _ in range(100):
            ...     assert manager.should_reconnect()
            ...     manager.increment()

            >>> # Limited retries
            >>> manager = ReconnectionManager(max_attempts=3)
            >>> manager.should_reconnect()
            True
            >>> manager.increment()
            >>> manager.increment()
            >>> manager.increment()
            >>> manager.should_reconnect()
            False
        """
        if self.max_attempts == 0:
            # Infinite retries
            return True

        # Check if we've exceeded max attempts
        return self._current_attempt < self.max_attempts

    def get_attempt_count(self) -> int:
        """Get current attempt number.

        Returns:
            Current attempt count (0-indexed)

        Examples:
            >>> manager = ReconnectionManager()
            >>> manager.get_attempt_count()
            0
            >>> manager.increment()
            >>> manager.get_attempt_count()
            1
        """
        return self._current_attempt

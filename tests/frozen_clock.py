"""Clock that moves only when a test says so, for the limits that take long."""

import asyncio
import time

STEP_SECONDS = 0.5


class FrozenClock:
    """
    Clock of the event loop, stopped by ``freezer``.

    Every timer runs at its own time as the clock advances. Connections and child
    processes go on in real time, which :meth:`eventually` waits for.
    """

    def __init__(self, freezer):
        self._freezer = freezer

    async def advance(self, seconds):
        """Let time pass, giving every timer the chance to run in order."""
        for _ in range(round(seconds / STEP_SECONDS)):
            self._freezer.tick(STEP_SECONDS)
            for _ in range(20):
                await asyncio.sleep(0)

    async def eventually(self, condition, attempts=500):
        """Wait in real time for a connection or a process."""
        loop = asyncio.get_running_loop()
        for _ in range(attempts):
            if condition():
                return
            await loop.run_in_executor(None, time.sleep, 0.01)
        message = "the condition was never met"
        raise AssertionError(message)

"""End of a child process."""

import asyncio
import contextlib

GRACE_SECONDS = 2


async def async_end_process(process: asyncio.subprocess.Process) -> None:
    """
    End a process and collect it, asking first and killing it if it stays.

    ``communicate`` reads what is left in the pipes, or a process blocked on a full
    one could not leave. A caller cancelled meanwhile kills the process at once.
    """
    try:
        with contextlib.suppress(ProcessLookupError):
            process.terminate()
        await _async_wait(process)
    finally:
        if process.returncode is None:
            with contextlib.suppress(ProcessLookupError):
                process.kill()
            await _async_wait(process)


async def _async_wait(process: asyncio.subprocess.Process) -> None:
    """Wait for the process to leave, but not forever."""
    with contextlib.suppress(TimeoutError):
        async with asyncio.timeout(GRACE_SECONDS):
            await process.communicate()

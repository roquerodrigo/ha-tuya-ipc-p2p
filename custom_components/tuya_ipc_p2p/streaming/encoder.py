"""Encoder of the frames of a camera as H.264."""

import asyncio
from typing import TYPE_CHECKING, cast

from ..const import LOGGER
from .encoder_arguments import OUTPUT_FRAME_RATE, encoder_arguments
from .process_end import async_end_process

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from tuya_ipc_p2p_sdk import CameraStream

_FRAME_INTERVAL_SECONDS = 1 / OUTPUT_FRAME_RATE
_READ_CHUNK_BYTES = 65536
_KEPT_MESSAGE_BYTES = 500

# Without output for this long, the encoder hangs or its consumer stopped reading.
STALL_TIMEOUT_SECONDS = 30

# How long an encoder that closed its output has to leave by itself.
EXIT_GRACE_SECONDS = 2


class TuyaIpcP2pEncoder:
    """Encoder of the frames of a camera as H.264, one process per consumer."""

    def __init__(self, ffmpeg_binary: str) -> None:
        """Name the program to run."""
        self._ffmpeg_binary = ffmpeg_binary

    async def async_transcode(
        self, stream: CameraStream, write: Callable[[bytes], Awaitable[None]]
    ) -> None:
        """
        Encode a camera until it stops sending or the consumer leaves.

        The process never outlives this call, however it ends.
        """
        try:
            process = await asyncio.create_subprocess_exec(
                self._ffmpeg_binary,
                *encoder_arguments(),
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
        except OSError as exception:
            LOGGER.error("Failed to start the video encoder: %s", exception)
            return
        messages = bytearray()
        try:
            async with asyncio.TaskGroup() as tasks:
                feeding = tasks.create_task(
                    _async_feed(cast("asyncio.StreamWriter", process.stdin), stream)
                )
                listening = tasks.create_task(
                    _async_collect(
                        cast("asyncio.StreamReader", process.stderr), messages
                    )
                )
                encoder_closed = await _async_forward(
                    cast("asyncio.StreamReader", process.stdout), write
                )
                feeding.cancel()
                if encoder_closed:
                    leaving = tasks.create_task(process.wait())
                    await asyncio.wait({leaving, listening}, timeout=EXIT_GRACE_SECONDS)
                    leaving.cancel()
                listening.cancel()
            if process.returncode:
                LOGGER.warning(
                    "The video encoder ended with code %s: %s",
                    process.returncode,
                    messages.decode(errors="replace").strip() or "no message",
                )
        finally:
            await async_end_process(process)


async def _async_feed(encoder: asyncio.StreamWriter, stream: CameraStream) -> None:
    """
    Write the latest frame at a steady cadence for as long as the camera is live.

    A camera that stopped closes the input, which makes the encoder finish and the
    consumer see the end of the stream instead of a picture that froze.
    """
    try:
        while stream.last_frame is not None:
            encoder.write(stream.last_frame)
            await encoder.drain()
            await asyncio.sleep(_FRAME_INTERVAL_SECONDS)
    except ConnectionError:
        LOGGER.debug("The video encoder closed its input")
    finally:
        encoder.close()


async def _async_collect(errors: asyncio.StreamReader, messages: bytearray) -> None:
    """Keep the end of what the encoder reports, whose pipe must not fill up."""
    while chunk := await errors.read(_READ_CHUNK_BYTES):
        messages += chunk
        del messages[:-_KEPT_MESSAGE_BYTES]


async def _async_forward(
    encoded: asyncio.StreamReader, write: Callable[[bytes], Awaitable[None]]
) -> bool:
    """Copy the video to the consumer, and return whether the encoder ended it."""
    try:
        while True:
            async with asyncio.timeout(STALL_TIMEOUT_SECONDS):
                chunk = await encoded.read(_READ_CHUNK_BYTES)
                if not chunk:
                    return True
                await write(chunk)
    except TimeoutError:
        LOGGER.warning("The video stopped for %s s, ending it", STALL_TIMEOUT_SECONDS)
    except ConnectionError:
        LOGGER.debug("The consumer of the video left")
    return False

"""Loopback server that hands the cameras to ffmpeg-based consumers as H.264."""

import asyncio
import secrets
from typing import TYPE_CHECKING

from aiohttp import web

from ..const import LOGGER
from .encoder import TuyaIpcP2pEncoder

if TYPE_CHECKING:
    from collections.abc import Mapping

    from .camera_session import TuyaIpcP2pCameraSession

# How long a consumer waits for the first picture of a camera that has none to show
# before the server gives up on it.
WARMUP_SECONDS = 45

# Longer than what ending an encoder takes, or it would be interrupted. The server
# waits this long twice, and only for a consumer that did not leave when its session
# closed.
SHUTDOWN_TIMEOUT_SECONDS = 5


class TuyaIpcP2pStreamServer:
    """
    Serves each camera as H.264 over MPEG-TS on the loopback interface.

    Home Assistant's own consumers reach a camera through the entity, but
    anything built on ffmpeg — the ``stream`` integration, the HomeKit
    bridges — is a separate process that can only be handed a URL. This is
    that URL, and it transcodes because those consumers do not accept MJPEG.

    One encoder runs per connected consumer rather than one shared by all:
    at this camera's resolution and frame rate an encoder costs very little,
    and a consumer that joins late gets its own clean start instead of the
    middle of somebody else's stream.

    It listens on the loopback interface only, and each camera sits behind a
    path minted per setup, so the stream is not readable by anything that cannot
    already read this integration's memory.
    """

    def __init__(
        self, sessions: Mapping[str, TuyaIpcP2pCameraSession], ffmpeg_binary: str
    ) -> None:
        """Name the cameras to serve; no port is bound until one is asked for."""
        self._tokens = {device_id: secrets.token_urlsafe(16) for device_id in sessions}
        self._sessions = {
            self._tokens[device_id]: session for device_id, session in sessions.items()
        }
        self._encoder = TuyaIpcP2pEncoder(ffmpeg_binary)
        self._lock = asyncio.Lock()
        self._runner: web.AppRunner | None = None
        self._stopped = False

    async def async_url(self, device_id: str) -> str | None:
        """
        Return the URL one camera is served on, binding the port on first use.

        Nothing listens until an ffmpeg consumer actually asks for a source,
        so an installation whose cameras are only ever viewed through Home
        Assistant never opens a port at all.
        """
        async with self._lock:
            if self._stopped:
                return None
            if self._runner is None:
                self._runner = await self._async_start()
            [(host, port)] = self._runner.addresses
        return f"http://{host}:{port}/{self._tokens[device_id]}"

    async def async_stop(self) -> None:
        """Stop serving for good and release the port, if one was ever bound."""
        self._stopped = True
        async with self._lock:
            runner, self._runner = self._runner, None
            if runner is not None:
                await runner.cleanup()

    async def _async_start(self) -> web.AppRunner:
        """Bind an ephemeral loopback port and start serving."""
        application = web.Application()
        application.router.add_get("/{token}", self._async_serve)
        runner = web.AppRunner(
            application,
            # The path is what protects a camera, so it stays out of the log.
            access_log=None,
            # Without it, a consumer that leaves is only noticed on the next write.
            handler_cancellation=True,
            shutdown_timeout=SHUTDOWN_TIMEOUT_SECONDS,
        )
        try:
            await runner.setup()
            await web.TCPSite(runner, "127.0.0.1", 0).start()
        except BaseException:
            await runner.cleanup()
            raise
        LOGGER.debug("Serving H.264 on %s", runner.addresses)
        return runner

    async def _async_serve(self, request: web.Request) -> web.StreamResponse:
        """Encode one camera until its picture is too old or the consumer leaves."""
        session = self._sessions.get(request.match_info["token"])
        if session is None:
            raise web.HTTPNotFound
        response = web.StreamResponse(
            headers={"Content-Type": "video/mp2t", "Cache-Control": "no-cache"}
        )
        async with session.async_viewing():
            if await session.async_wait_for_picture(WARMUP_SECONDS):
                await response.prepare(request)
                await self._encoder.async_transcode(
                    session.current_picture, response.write
                )
        if not response.prepared:
            raise web.HTTPServiceUnavailable
        return response

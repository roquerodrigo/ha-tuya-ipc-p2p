"""Live video and snapshots of a camera."""

from contextlib import aclosing
from typing import TYPE_CHECKING, cast

from aiohttp import web
from homeassistant.components.camera import Camera, CameraEntityFeature

from ..const import LOGGER
from ..entities import TuyaIpcP2pEntity

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator

    from ..coordinators import TuyaIpcP2pCameraStatesCoordinator
    from ..models import TuyaIpcP2pCameraConfig
    from ..streaming import TuyaIpcP2pCameraSession, TuyaIpcP2pStreamServer

# How long a snapshot waits for a cold session before answering with nothing.
# Callers give up long before a full cold start.
SNAPSHOT_WARMUP_SECONDS = 5

_BOUNDARY = "tuyaipcp2pframe"
_PART_HEADER = (
    f"--{_BOUNDARY}\r\nContent-Type: image/jpeg\r\nContent-Length: %d\r\n\r\n"
)


class TuyaIpcP2pCamera(TuyaIpcP2pEntity, Camera):
    """
    One Tuya IPC camera, served as MJPEG and JPEG snapshots.

    The device speaks MJPEG and nothing else. This entity serves it directly
    as multipart MJPEG, and additionally publishes a loopback URL as its
    stream source, because every ffmpeg-based consumer — the HomeKit bridges
    above all — is a separate process that can only be handed a URL, and
    refuses a camera that offers none.
    """

    _attr_name = None
    _attr_supported_features = CameraEntityFeature.STREAM

    def __init__(
        self,
        coordinator: TuyaIpcP2pCameraStatesCoordinator,
        camera: TuyaIpcP2pCameraConfig,
        session: TuyaIpcP2pCameraSession,
        stream_server: TuyaIpcP2pStreamServer,
    ) -> None:
        """Bind the entity to one camera and to the server of its H.264 video."""
        TuyaIpcP2pEntity.__init__(self, coordinator, camera, session)
        Camera.__init__(self)
        self._stream_server = stream_server
        self._was_streaming = False

    @property
    def unique_id(self) -> str:
        """Return a unique id derived from the Tuya device id."""
        return f"{self._camera['device_id']}_camera"

    @property
    def is_streaming(self) -> bool:
        """Return whether frames are currently arriving from this camera."""
        return self._camera_session.stream.streaming

    async def async_added_to_hass(self) -> None:
        """Connect to the camera at once when it is to be kept connected."""
        await super().async_added_to_hass()
        self.async_on_remove(
            self._camera_session.stream.add_state_listener(self._reopen_video)
        )
        if self._camera_session.keep_connected:
            await self._camera_session.async_connect()

    async def stream_source(self) -> str | None:
        """
        Return the loopback URL an ffmpeg consumer can open.

        The session is brought up here rather than when the consumer connects,
        so a cold start overlaps with whatever the caller does next instead of
        stalling its first read.
        """
        await self._camera_session.async_connect()
        return await self._stream_server.async_url(self._camera["device_id"])

    async def async_camera_image(
        self,
        width: int | None = None,  # noqa: ARG002 -- part of the signature Home Assistant calls
        height: int | None = None,  # noqa: ARG002 -- part of the signature Home Assistant calls
    ) -> bytes | None:
        """
        Return the most recent JPEG the camera produced.

        Bringing a cold session up takes several seconds — login, signaling,
        relay, the channel-0 handshake — and callers time out well before that.
        So a snapshot answers with the last frame this camera produced and lets
        the session come up behind it; only the first snapshot after a restart
        has to wait at all.
        """
        await self._camera_session.async_connect()
        return await self._camera_session.stream.async_wait_for_frame(
            SNAPSHOT_WARMUP_SECONDS
        )

    async def handle_async_mjpeg_stream(
        self, request: web.Request
    ) -> web.StreamResponse:
        """
        Serve the camera as multipart MJPEG, pushed as the frames arrive.

        Frames are written as the device produces them rather than polled at a
        fixed rate, so a viewer sees every frame this camera sends and nothing
        is duplicated in between. The picture resumes by itself when the camera
        drops and reconnects.
        """
        response = web.StreamResponse(
            headers={
                "Content-Type": f"multipart/x-mixed-replace; boundary={_BOUNDARY}",
                "Cache-Control": "no-cache",
            }
        )
        async with self._camera_session.async_viewing():
            await response.prepare(request)
            try:
                async with aclosing(
                    cast(
                        "AsyncGenerator[bytes]",
                        self._camera_session.stream.async_frames(),
                    )
                ) as frames:
                    async for frame in frames:
                        header = (_PART_HEADER % len(frame)).encode()
                        await response.write(header + frame + b"\r\n")
            except ConnectionError:
                LOGGER.debug("An MJPEG viewer went away")
        return response

    def _reopen_video(self) -> None:
        """
        Make Home Assistant open the H.264 video again as soon as the camera is back.

        After a failure its stream waits before the next attempt, 10 seconds longer
        each time, which adds up to minutes after a long outage. A stream that is
        not waiting is left alone, because this restarts it.
        """
        was_streaming, self._was_streaming = self._was_streaming, self.is_streaming
        if was_streaming or not self._was_streaming or self.stream is None:
            return
        if not self.stream.available:
            self.stream.update_source(self.stream.source)

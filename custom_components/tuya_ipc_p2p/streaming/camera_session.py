"""Owner of the connection to one camera."""

import asyncio
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING

from homeassistant.helpers.event import async_call_later

from ..const import LOGGER

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Awaitable, Callable
    from datetime import datetime

    from homeassistant.core import HomeAssistant
    from tuya_ipc_p2p_sdk import CameraStream

# How long an on-demand connection stays up after the last use, so a snapshot or
# a quick reconnect does not pay for a whole new session.
IDLE_SHUTDOWN_SECONDS = 60

# Home Assistant waits for an unload without a limit of its own, so a camera that
# does not confirm its release would hold the unload and the reload forever.
RELEASE_TIMEOUT_SECONDS = 8

# How long a picture that is not followed by another is still shown. After a drop the
# SDK waits 8 seconds and connects again, which takes a few more, and it waits
# another 11 when the camera refuses that attempt because it still holds the old
# connection. Both fit here, so a consumer that opens the video only once, as HomeKit
# does, survives an ordinary reconnection.
FROZEN_PICTURE_LIMIT_SECONDS = 30

_PICTURE_CHECK_SECONDS = 0.1


class TuyaIpcP2pCameraSession:
    """
    Owner of the connection to one camera.

    Whoever needs the camera asks this class, because a start and a stop of the
    stream of the SDK must never overlap: it ignores a start that arrives before
    the stop ended, and the camera would stay disconnected.

    A camera is known in the log by its number, which is its position in the
    config entry and in the diagnostics: its id and its name identify the user.
    """

    def __init__(
        self,
        hass: HomeAssistant,
        stream: CameraStream,
        number: int,
        *,
        keep_connected: bool,
    ) -> None:
        """Take over a stream that nobody started."""
        self._hass = hass
        self._stream = stream
        self._number = number
        self._keep_connected = keep_connected
        self._lock = asyncio.Lock()
        self._viewers = 0
        self._viewing: set[asyncio.Timeout] = set()
        self._cancel_idle_release: Callable[[], None] | None = None
        self._closed = False
        self._picture: bytes | None = None
        self._picture_since = 0.0
        self._picture_expired = False
        # Without a viewer, this is what notes when the last picture arrived.
        stream.add_state_listener(self._note_picture)

    @property
    def stream(self) -> CameraStream:
        """The stream of the SDK, to be read and never started or stopped."""
        return self._stream

    @property
    def keep_connected(self) -> bool:
        """
        Whether the connection is held open rather than brought up on demand.

        These cameras serve one client at a time, so holding the connection means
        the vendor app cannot connect while the entry is loaded.
        """
        return self._keep_connected

    @property
    def viewer_count(self) -> int:
        """How many viewers are being served right now."""
        return self._viewers

    def adopt_local_key(self, local_key: str) -> None:
        """
        Use a rotated local key from the next connection on.

        Re-pairing a camera changes the key, which protects the signaling and the
        login on the camera. With the old one the camera stops answering.
        """
        if local_key != self._stream.local_key:
            LOGGER.info("Camera %s: adopting a new local key", self._number)
            self._stream.local_key = local_key

    async def async_connect(self) -> None:
        """Bring the connection up, and keep it for a while without a viewer."""
        self._release_later()
        async with self._lock:
            if self._closed or self._stream.running:
                return
            LOGGER.debug("Camera %s: connecting", self._number)
            self._picture_since = asyncio.get_running_loop().time()
            await self._stream.async_start()

    @asynccontextmanager
    async def async_viewing(self) -> AsyncIterator[None]:
        """
        Keep the camera connected while the block runs.

        Closing the session interrupts the block and leaves it, so a viewer never
        outlives the camera.
        """
        self._viewers += 1
        try:
            await self.async_connect()
            async with asyncio.timeout(0 if self._closed else None) as viewing:
                self._viewing.add(viewing)
                try:
                    yield
                finally:
                    self._viewing.discard(viewing)
        except TimeoutError:
            if not self._closed:
                raise
        finally:
            self._viewers -= 1
            self._release_later()

    def current_picture(self) -> bytes | None:
        """
        Return the picture to show now, or nothing once it is too old.

        The SDK keeps the last picture of a connection that ended. It bridges a
        short drop, and the time a released camera takes to connect again, but it
        never stays longer than the limit: neither a new viewer nor a new connection
        brings back a picture that already ran out, only a new one does.
        """
        self._note_picture()
        shown_for = asyncio.get_running_loop().time() - self._picture_since
        if shown_for >= FROZEN_PICTURE_LIMIT_SECONDS:
            self._picture_expired = True
        return None if self._picture_expired else self._picture

    async def async_wait_for_picture(self, timeout_seconds: float) -> bool:
        """Wait until there is a picture to show, and return whether there is."""
        try:
            async with asyncio.timeout(timeout_seconds):
                # The SDK does not announce a frame that ends a short silence.
                while self.current_picture() is None:  # noqa: ASYNC110
                    await asyncio.sleep(_PICTURE_CHECK_SECONDS)
        except TimeoutError:
            return False
        return True

    async def async_close(self) -> None:
        """Interrupt every viewer and release the camera for good."""
        self._closed = True
        self._cancel_pending_release()
        now = asyncio.get_running_loop().time()
        while self._viewing:
            self._viewing.pop().reschedule(now)
        async with self._lock:
            await self._async_release(self._stream.async_close())

    def _note_picture(self) -> None:
        """Restart the clock when the camera sent another picture."""
        # Each frame of the SDK is a new object, even when nothing moved.
        if self._stream.last_frame is not self._picture:
            self._picture = self._stream.last_frame
            self._picture_since = asyncio.get_running_loop().time()
            self._picture_expired = False

    def _release_later(self) -> None:
        """Count the idle time from now on."""
        self._cancel_pending_release()
        if not self._keep_connected and not self._closed:
            self._cancel_idle_release = async_call_later(
                self._hass, IDLE_SHUTDOWN_SECONDS, self._async_release_when_idle
            )

    def _cancel_pending_release(self) -> None:
        """Drop the scheduled release, if there is one."""
        if self._cancel_idle_release is not None:
            self._cancel_idle_release()
            self._cancel_idle_release = None

    async def _async_release_when_idle(self, _now: datetime) -> None:
        """Release the camera; a viewer still there counts the time again on leaving."""
        self._cancel_idle_release = None
        async with self._lock:
            used_again = self._viewers or self._cancel_idle_release is not None
            if used_again or self._closed:
                return
            if self._stream.needs_power_cycle and not self._stream.streaming:
                # The SDK makes long pauses between the attempts on this camera, and
                # a new start would skip the pause. There is nothing to release yet.
                self._release_later()
                return
            LOGGER.debug("Camera %s: releasing it, nobody is watching", self._number)
            await self._async_release(self._stream.async_stop())

    async def _async_release(self, stop: Awaitable[None]) -> None:
        """Await a stop of the stream, which must neither fail nor hang the caller."""
        try:
            async with asyncio.timeout(RELEASE_TIMEOUT_SECONDS) as limit:
                await stop
        except Exception:  # noqa: BLE001 -- the caller has more to release
            LOGGER.exception("Failed to release camera %s", self._number)
        else:
            # The SDK takes the interruption for its own and returns normally.
            if limit.expired():
                LOGGER.warning(
                    "Failed to release camera %s: no answer in %s s",
                    self._number,
                    RELEASE_TIMEOUT_SECONDS,
                )

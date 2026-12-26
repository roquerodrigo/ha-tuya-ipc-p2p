"""How the H.264 video of Home Assistant comes back after an outage."""

import asyncio
import sys
import urllib.error
import urllib.request
from types import SimpleNamespace

import pytest
from homeassistant.components.camera import async_get_stream_source
from homeassistant.components.camera.helper import get_camera_from_entity_id
from homeassistant.components.camera.prefs import DynamicStreamSettings
from homeassistant.components.stream import Stream
from homeassistant.components.stream.core import STREAM_SETTINGS_NON_LL_HLS
from homeassistant.components.stream.exceptions import StreamWorkerError
from homeassistant.helpers import entity_registry as er

from custom_components.tuya_ipc_p2p.streaming import camera_session, stream_server

from ..conftest import CAMERA_ENTITY, DEVICE_ID, eventually

FRAME = b"frame."


@pytest.fixture(autouse=True)
def short_times(monkeypatch):
    monkeypatch.setattr(camera_session, "FROZEN_PICTURE_LIMIT_SECONDS", 0.5)
    monkeypatch.setattr(stream_server, "WARMUP_SECONDS", 0.2)


@pytest.fixture
def opened(monkeypatch):
    """Read the video as the worker of Home Assistant does, without its decoder."""
    opened = []

    def _read_until_the_end(
        source, _options, _settings, _state, _converter, quit_event
    ):
        opened.append(source)
        try:
            with urllib.request.urlopen(source, timeout=5) as video:  # noqa: S310
                while video.read(len(FRAME)):
                    if quit_event.is_set():
                        return
        except urllib.error.HTTPError as error:
            raise StreamWorkerError(str(error)) from error
        message = "Stream ended; no additional packets"
        raise StreamWorkerError(message)

    worker = SimpleNamespace(
        StreamState=lambda *_arguments: SimpleNamespace(discontinuity=lambda: None),
        stream_worker=_read_until_the_end,
    )
    monkeypatch.setitem(sys.modules, "homeassistant.components.stream.worker", worker)
    monkeypatch.setattr("homeassistant.components.stream._should_retry", lambda: True)
    return opened


@pytest.fixture
def broken_ffmpeg(ffmpeg):
    ffmpeg.behave("crash")


@pytest.fixture
def session(loaded_entry):
    return loaded_entry.runtime_data.sessions[DEVICE_ID]


@pytest.fixture
async def stream(hass, loaded_entry, camera, opened, socket_enabled):
    """Return the stream of Home Assistant reading the video of the camera."""
    camera.filming = FRAME
    stream = Stream(
        hass,
        await async_get_stream_source(hass, CAMERA_ENTITY),
        pyav_options={},
        stream_settings=STREAM_SETTINGS_NON_LL_HLS,
        dynamic_stream_settings=DynamicStreamSettings(),
    )
    get_camera_from_entity_id(hass, CAMERA_ENTITY).stream = stream
    await stream.start()
    await eventually(lambda: opened)
    yield stream
    await stream.stop()


async def test_the_video_returns_with_the_camera(stream, session, camera, opened):
    await eventually(lambda: session.viewer_count)
    camera.busy = True
    camera.drop()
    await eventually(lambda: not stream.available)
    assert len(opened) == 1

    # Home Assistant alone would wait 10 seconds here, and longer each time.
    camera.busy = False
    await eventually(lambda: len(opened) == 2, 2)
    await eventually(lambda: stream.available)


async def test_a_video_that_goes_on_is_not_opened_again(
    stream, session, camera, opened
):
    await eventually(lambda: session.viewer_count)
    camera.drop()
    await eventually(lambda: len(camera.sessions) == 2)
    await eventually(lambda: camera.session and camera.session.frame_count > 10)
    assert len(opened) == 1
    assert stream.available


async def test_a_video_that_fails_with_the_camera_live_is_left_to_home_assistant(
    broken_ffmpeg, stream, session, opened
):
    """Only the return of the camera is a reason to open it again."""
    await eventually(lambda: session.stream.streaming)
    await eventually(lambda: not stream.available)
    attempts = len(opened)
    # What the SDK does on every change, such as motion.
    session.stream._notify_state()
    await asyncio.sleep(0.5)
    assert len(opened) == attempts


async def test_a_removed_entity_no_longer_follows_the_stream(hass, session, camera):
    await eventually(lambda: camera.session)
    listeners = len(session.stream._state_listeners)
    er.async_get(hass).async_remove(CAMERA_ENTITY)
    await hass.async_block_till_done()
    assert len(session.stream._state_listeners) == listeners - 2

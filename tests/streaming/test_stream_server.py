import asyncio
import time
from unittest.mock import patch

import aiohttp
import pytest
from aiohttp import web
from homeassistant.components.camera import async_get_stream_source
from homeassistant.const import EVENT_HOMEASSISTANT_STOP

from custom_components.tuya_ipc_p2p.streaming import camera_session, stream_server

from ..conftest import CAMERA_ENTITY, DEVICE_ID, eventually

IDLE_SECONDS = 0.2
FRAME = b"frame."
NEW_FRAME = b"again."
WARMUP_SECONDS = stream_server.WARMUP_SECONDS

pytestmark = pytest.mark.usefixtures("socket_enabled")

on_demand = pytest.mark.parametrize("options", [{"keep_connected": False}])
any_mode = pytest.mark.parametrize(
    "options", [{"keep_connected": False}, {"keep_connected": True}]
)


@pytest.fixture(autouse=True)
def short_times(monkeypatch):
    monkeypatch.setattr(camera_session, "IDLE_SHUTDOWN_SECONDS", IDLE_SECONDS)
    monkeypatch.setattr(camera_session, "FROZEN_PICTURE_LIMIT_SECONDS", 1)
    monkeypatch.setattr(stream_server, "WARMUP_SECONDS", 1)


@pytest.fixture
def filming(camera):
    camera.filming = FRAME
    return camera


@pytest.fixture
def session(loaded_entry):
    return loaded_entry.runtime_data.sessions[DEVICE_ID]


@pytest.fixture
async def url(hass, loaded_entry):
    return await async_get_stream_source(hass, CAMERA_ENTITY)


@pytest.fixture
async def http():
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10)) as client:
        yield client


async def test_the_video_reaches_the_consumer(filming, url, http):
    async with http.get(url) as response:
        assert response.status == 200
        assert response.headers["Content-Type"] == "video/mp2t"
        assert await response.content.readexactly(len(FRAME)) == FRAME


@on_demand
async def test_a_consumer_keeps_the_camera_connected(filming, url, http, session):
    async with http.get(url) as response:
        await response.content.readexactly(len(FRAME))
        assert session.viewer_count == 1
        await asyncio.sleep(4 * IDLE_SECONDS)
        await response.content.readexactly(len(FRAME))
        assert session.stream.streaming
        assert len(filming.sessions) == 1
    await eventually(lambda: not session.stream.running)
    assert filming.session is None


@on_demand
async def test_a_consumer_that_returns_later_connects_and_releases_the_camera(
    filming, url, http, session
):
    """Home Assistant keeps the URL it was given and opens it again by itself."""
    await eventually(lambda: not session.stream.running)
    async with http.get(url) as response:
        await response.content.readexactly(len(FRAME))
        assert filming.session is not None
    await eventually(lambda: not session.stream.running)


@any_mode
async def test_the_video_goes_through_a_short_drop(filming, url, http, ffmpeg):
    async with http.get(url) as response:
        await response.content.readexactly(len(FRAME))
        filming.busy = True
        filming.filming = NEW_FRAME
        filming.drop()
        await asyncio.sleep(0.5)
        filming.busy = False
        async with asyncio.timeout(2):
            await response.content.readuntil(NEW_FRAME)
    assert len(ffmpeg.started) == 1


@any_mode
async def test_a_long_drop_ends_the_video(filming, url, http, ffmpeg):
    async with http.get(url) as response:
        await response.content.readexactly(len(FRAME))
        filming.busy = True
        filming.filming = NEW_FRAME
        filming.drop()
        started = time.monotonic()
        async with asyncio.timeout(3):
            await response.content.read()
        assert time.monotonic() - started > 0.9
    await eventually(lambda: not ffmpeg.running)

    # The old picture ran out, so nothing is served until the camera films again.
    async with http.get(url) as response:
        assert response.status == 503
    filming.busy = False
    async with http.get(url) as response:
        assert await response.content.readexactly(len(FRAME)) == NEW_FRAME


async def test_a_camera_that_goes_silent_ends_the_video(filming, url, http, session):
    async with http.get(url) as response:
        await response.content.readexactly(len(FRAME))
        filming.filming = None
        async with asyncio.timeout(3):
            await response.content.read()
    assert session.stream.streaming


@on_demand
async def test_the_video_opens_with_the_last_picture_while_the_camera_connects(
    filming, url, http, session
):
    async with http.get(url) as response:
        await response.content.readexactly(len(FRAME))
    await eventually(lambda: not session.stream.running)
    filming.filming = None
    async with http.get(url) as response:
        assert await response.content.readexactly(len(FRAME)) == FRAME
        async with asyncio.timeout(3):
            await response.content.read()


async def test_a_consumer_that_leaves_ends_its_encoder(
    filming, url, http, ffmpeg, session
):
    async with http.get(url) as staying:
        await staying.content.readexactly(len(FRAME))
        async with http.get(url) as leaving:
            await leaving.content.readexactly(len(FRAME))
            assert session.viewer_count == 2
        await eventually(lambda: session.viewer_count == 1)
        await eventually(lambda: len(ffmpeg.running) == 1)
        await staying.content.readexactly(len(FRAME))
    await eventually(lambda: not ffmpeg.running)


async def test_a_consumer_that_leaves_during_the_warm_up(
    camera, url, http, ffmpeg, session
):
    request = asyncio.create_task(http.get(url))
    await eventually(lambda: session.viewer_count == 1)
    request.cancel()
    await eventually(lambda: session.viewer_count == 0, 0.5)
    camera.filming = FRAME
    await eventually(lambda: session.stream.streaming)
    await asyncio.sleep(0.2)
    assert ffmpeg.started == []


async def test_unloading_with_a_consumer_is_quick(
    hass, loaded_entry, filming, url, http, ffmpeg
):
    async with http.get(url) as response:
        await response.content.readexactly(len(FRAME))
        started = time.monotonic()
        assert await hass.config_entries.async_unload(loaded_entry.entry_id)
        assert time.monotonic() - started < 2
        assert ffmpeg.running == []
        assert filming.session is None
        await response.content.read()


async def test_stopping_home_assistant_releases_everything(
    hass, loaded_entry, filming, url, http, ffmpeg
):
    async with http.get(url) as response:
        await response.content.readexactly(len(FRAME))
        hass.bus.async_fire(EVENT_HOMEASSISTANT_STOP)
        await eventually(lambda: not ffmpeg.running)
        await eventually(lambda: filming.session is None)
    with pytest.raises(aiohttp.ClientConnectorError):
        await http.get(url)


async def test_only_the_path_of_a_camera_is_served(url, http):
    assert DEVICE_ID not in url
    async with http.get(url.rpartition("/")[0] + "/another-path") as response:
        assert response.status == 404


async def test_a_consumer_waits_45_seconds_for_the_first_picture(
    loaded_entry, url, clock, monkeypatch
):
    monkeypatch.setattr(stream_server, "WARMUP_SECONDS", WARMUP_SECONDS)
    session = loaded_entry.runtime_data.sessions[DEVICE_ID]
    async with aiohttp.ClientSession() as client:
        request = asyncio.create_task(client.get(url))
        await clock.eventually(lambda: session.viewer_count)
        await clock.advance(44)
        assert not request.done()
        await clock.advance(2)
        await clock.eventually(request.done)
        assert (await request).status == 503


async def test_the_path_stays_out_of_the_log(url, http, caplog):
    async with http.get(url) as response:
        assert response.status == 503
    assert url.rpartition("/")[2] not in caplog.text


async def test_no_port_is_bound_until_a_url_is_asked_for(loaded_entry):
    server = loaded_entry.runtime_data.stream_server
    assert server._runner is None
    await server.async_url(DEVICE_ID)
    assert server._runner is not None


async def test_a_stopped_server_never_binds_a_port_again(loaded_entry):
    server = loaded_entry.runtime_data.stream_server
    await server.async_stop()
    assert await server.async_url(DEVICE_ID) is None
    assert server._runner is None


async def test_concurrent_requests_bind_one_port(loaded_entry):
    server = loaded_entry.runtime_data.stream_server
    urls = await asyncio.gather(*(server.async_url(DEVICE_ID) for _ in range(5)))
    assert len(set(urls)) == 1


async def test_a_port_that_cannot_be_bound_is_tried_again(loaded_entry, http):
    server = loaded_entry.runtime_data.stream_server
    with (
        patch.object(web.TCPSite, "start", side_effect=OSError("no port left")),
        pytest.raises(OSError, match="no port left"),
    ):
        await server.async_url(DEVICE_ID)
    assert (await server.async_url(DEVICE_ID)).startswith("http://127.0.0.1:")


def test_the_time_limits():
    """A consumer gets the time an encoder takes to leave, asked and then killed."""
    from custom_components.tuya_ipc_p2p.streaming import process_end

    assert stream_server.SHUTDOWN_TIMEOUT_SECONDS > 2 * process_end.GRACE_SECONDS

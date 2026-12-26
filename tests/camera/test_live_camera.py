import asyncio

import pytest
from homeassistant.components.camera import (
    CameraEntityFeature,
    async_get_image,
    async_get_stream_source,
)
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er

from custom_components.tuya_ipc_p2p.streaming import camera_session

from ..conftest import CAMERA_ENTITY, DEVICE_ID, JPEG, eventually

MJPEG_URL = f"/api/camera_proxy_stream/{CAMERA_ENTITY}"
FIRST = b"first-frame"
SECOND = b"second-frame"

on_demand = pytest.mark.parametrize("options", [{"keep_connected": False}])


@pytest.fixture
def session(loaded_entry):
    return loaded_entry.runtime_data.sessions[DEVICE_ID]


@pytest.fixture
def short_idle_time(monkeypatch):
    monkeypatch.setattr(camera_session, "IDLE_SHUTDOWN_SECONDS", 0.2)


async def test_identity(hass, loaded_entry):
    entity = er.async_get(hass).async_get(CAMERA_ENTITY)
    assert entity.unique_id == f"{DEVICE_ID}_camera"
    state = hass.states.get(CAMERA_ENTITY)
    assert state.attributes["supported_features"] == CameraEntityFeature.STREAM


async def test_the_state_follows_the_stream(hass, loaded_entry, camera):
    assert hass.states.get(CAMERA_ENTITY).state == "idle"
    await eventually(lambda: camera.session)
    camera.deliver(JPEG)
    assert hass.states.get(CAMERA_ENTITY).state == "streaming"
    camera.drop()
    await eventually(lambda: hass.states.get(CAMERA_ENTITY).state == "idle")


async def test_a_camera_kept_connected_connects_at_setup(loaded_entry, camera):
    await eventually(lambda: camera.session)


@on_demand
async def test_an_on_demand_camera_connects_only_when_asked(
    hass, session, camera, socket_enabled
):
    await asyncio.sleep(0.1)
    assert camera.sessions == []
    assert await async_get_stream_source(hass, CAMERA_ENTITY) is not None
    await eventually(lambda: camera.session)


async def test_a_snapshot_is_the_last_frame(hass, live_camera):
    assert (await async_get_image(hass, CAMERA_ENTITY)).content == JPEG


async def test_a_snapshot_waits_for_a_cold_session(hass, loaded_entry, camera):
    snapshot = asyncio.create_task(async_get_image(hass, CAMERA_ENTITY))
    await eventually(lambda: camera.session)
    await asyncio.sleep(0.05)
    assert not snapshot.done()
    camera.deliver(JPEG)
    assert (await snapshot).content == JPEG


async def test_a_snapshot_waits_5_seconds_for_the_first_picture(
    hass, clock, loaded_entry
):
    snapshot = asyncio.create_task(async_get_image(hass, CAMERA_ENTITY))
    await clock.advance(4.5)
    assert not snapshot.done()
    await clock.advance(1.5)
    assert snapshot.done()
    with pytest.raises(HomeAssistantError):
        await snapshot


@on_demand
async def test_a_snapshot_after_an_idle_time_shows_the_last_picture(
    hass, short_idle_time, session, camera
):
    camera.filming = JPEG
    await async_get_image(hass, CAMERA_ENTITY)
    await eventually(lambda: not session.stream.running)
    camera.filming = None
    assert (await async_get_image(hass, CAMERA_ENTITY)).content == JPEG
    await eventually(lambda: camera.session)


async def test_the_viewer_gets_every_frame(loaded_entry, camera, hass_client):
    client = await hass_client()
    async with client.get(MJPEG_URL) as response:
        assert response.status == 200
        boundary = response.headers["Content-Type"].partition("boundary=")[2]
        await eventually(lambda: camera.session)
        for frame in (FIRST, SECOND):
            camera.deliver(frame)
            part = (
                f"--{boundary}\r\nContent-Type: image/jpeg\r\n"
                f"Content-Length: {len(frame)}\r\n\r\n"
            ).encode()
            expected = part + frame + b"\r\n"
            assert await response.content.readexactly(len(expected)) == expected


@on_demand
async def test_a_viewer_keeps_the_camera_until_it_leaves(
    short_idle_time, session, camera, hass_client
):
    camera.filming = FIRST
    client = await hass_client()
    async with client.get(MJPEG_URL) as response:
        await response.content.readuntil(FIRST)
        await asyncio.sleep(0.6)
        assert session.viewer_count == 1
        assert len(camera.sessions) == 1
        await response.content.readuntil(FIRST)
    await eventually(lambda: session.viewer_count == 0)
    assert session.stream.viewer_count == 0
    await eventually(lambda: not session.stream.running)


async def test_a_viewer_of_a_silent_camera_is_noticed_when_it_leaves(
    session, hass_client
):
    client = await hass_client()
    async with client.get(MJPEG_URL):
        await eventually(lambda: session.stream.viewer_count == 1)
    await eventually(lambda: session.viewer_count == 0)
    assert session.stream.viewer_count == 0


async def test_the_picture_resumes_when_the_camera_reconnects(live_camera, hass_client):
    client = await hass_client()
    async with client.get(MJPEG_URL) as response:
        await response.content.readuntil(JPEG)
        live_camera.filming = SECOND
        live_camera.drop()
        async with asyncio.timeout(2):
            await response.content.readuntil(SECOND)


async def test_unloading_ends_the_viewers(hass, loaded_entry, live_camera, hass_client):
    client = await hass_client()
    async with client.get(MJPEG_URL) as response:
        await response.content.readuntil(JPEG)
        assert await hass.config_entries.async_unload(loaded_entry.entry_id)
        async with asyncio.timeout(2):
            await response.content.read()


async def test_a_camera_the_account_reports_offline_is_unavailable(
    hass, loaded_entry, camera
):
    camera.online = False
    await loaded_entry.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get(CAMERA_ENTITY).state == STATE_UNAVAILABLE


async def test_a_camera_the_account_does_not_list_is_unavailable_until_it_returns(
    hass, loaded_entry, cloud
):
    listed, cloud.cameras = cloud.cameras, {}
    await loaded_entry.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get(CAMERA_ENTITY).state == STATE_UNAVAILABLE
    cloud.cameras = listed
    await loaded_entry.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get(CAMERA_ENTITY).state != STATE_UNAVAILABLE

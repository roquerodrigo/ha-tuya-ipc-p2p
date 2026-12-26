"""Limits of a session at their real length, on a clock that the test moves."""

import asyncio

import pytest

from custom_components.tuya_ipc_p2p.api import TuyaIpcP2pApiClient
from custom_components.tuya_ipc_p2p.streaming import TuyaIpcP2pCameraSession

from ..conftest import CREDENTIALS, DEVICE_ID, LOCAL_KEY

OLD = b"old-picture"
NEW = b"new-picture"


@pytest.fixture
async def new_session(hass, clock, cloud, camera):
    sessions = []

    async def _new_session(*, keep_connected=False):
        client = TuyaIpcP2pApiClient(**CREDENTIALS, session=None)
        stream = client.create_stream(DEVICE_ID, LOCAL_KEY, 6.0)
        session = TuyaIpcP2pCameraSession(
            hass, stream, 1, keep_connected=keep_connected
        )
        sessions.append(session)
        await session.async_connect()
        await clock.advance(0.5)
        return session

    yield _new_session
    for session in sessions:
        await session.async_close()


async def test_an_unused_camera_is_released_after_a_minute(new_session, clock):
    session = await new_session()
    await clock.advance(58)
    assert session.stream.running
    await clock.advance(3)
    assert not session.stream.running


async def test_a_picture_bridges_a_drop_of_up_to_30_seconds(new_session, clock, camera):
    session = await new_session(keep_connected=True)
    camera.deliver(OLD)
    camera.busy = True
    camera.drop()
    await clock.advance(29)
    assert not session.stream.streaming
    assert session.current_picture() == OLD
    await clock.advance(2)
    assert session.current_picture() is None


async def test_a_new_picture_starts_the_time_again(new_session, clock, camera):
    session = await new_session(keep_connected=True)
    camera.deliver(OLD)
    await clock.advance(20)
    camera.deliver(NEW)
    assert session.current_picture() == NEW
    await clock.advance(20)
    assert session.current_picture() == NEW


async def test_the_same_picture_sent_again_is_a_new_one(new_session, clock, camera):
    session = await new_session(keep_connected=True)
    for _ in range(3):
        camera.deliver(bytes(bytearray(OLD)))
        assert session.current_picture() == OLD
        await clock.advance(20)


async def test_a_camera_that_goes_silent_has_the_same_limit(new_session, clock, camera):
    session = await new_session(keep_connected=True)
    camera.deliver(OLD)
    assert session.current_picture() == OLD
    await clock.advance(31)
    assert session.stream.streaming
    assert session.current_picture() is None
    # A frame that ends a short silence is not announced by the SDK.
    waiting = asyncio.create_task(session.async_wait_for_picture(10))
    await clock.advance(1)
    camera.deliver(NEW)
    await clock.advance(1)
    assert waiting.done()
    assert await waiting


async def test_the_last_picture_is_shown_while_a_released_camera_connects(
    new_session, clock, camera
):
    session = await new_session()
    camera.deliver(OLD)
    await clock.advance(65)
    assert not session.stream.running
    await clock.advance(600)

    await session.async_connect()
    await clock.advance(20)
    assert session.current_picture() == OLD
    await clock.advance(11)
    assert session.current_picture() is None


async def test_a_picture_that_ran_out_does_not_return(new_session, clock, camera):
    session = await new_session()
    camera.deliver(OLD)
    await clock.advance(31)
    assert session.current_picture() is None
    await clock.advance(35)
    assert not session.stream.running

    await session.async_connect()
    await clock.advance(0.5)
    assert session.current_picture() is None
    assert not await _wait_and_advance(session, clock)
    camera.deliver(NEW)
    assert await session.async_wait_for_picture(1)
    assert session.current_picture() == NEW


async def test_a_drop_that_nobody_watched_counts_from_the_drop(
    new_session, clock, camera
):
    session = await new_session(keep_connected=True)
    camera.deliver(OLD)
    await clock.advance(20)
    camera.busy = True
    camera.deliver(NEW)
    camera.drop()
    await clock.advance(25)
    assert session.current_picture() == NEW
    await clock.advance(6)
    assert session.current_picture() is None


async def test_a_camera_that_needs_a_power_cycle_keeps_its_long_pause(
    new_session, clock, cloud, camera
):
    cloud.refused_retry_seconds = 900
    camera.busy = True
    session = await new_session()
    await clock.advance(5)
    assert session.stream.needs_power_cycle
    offers = len(camera.sessions)
    for _ in range(6):
        await session.async_connect()
        await clock.advance(65)
    assert len(camera.sessions) == offers
    await clock.advance(900 - 6 * 65)
    assert len(camera.sessions) == offers + 1


async def test_a_camera_that_returns_from_a_power_cycle_is_released(
    new_session, clock, cloud, camera
):
    cloud.refused_retry_seconds = 100
    camera.busy = True
    session = await new_session()
    await clock.advance(5)
    camera.busy = False
    await clock.advance(100)
    camera.deliver(NEW)
    assert session.stream.streaming
    await clock.advance(61)
    assert not session.stream.running


async def test_closing_stops_the_attempts_on_a_camera_that_needs_a_power_cycle(
    new_session, clock, cloud, camera
):
    cloud.refused_retry_seconds = 900
    camera.busy = True
    session = await new_session()
    await clock.advance(5)
    assert session.stream.needs_power_cycle
    await session.async_close()
    assert not session.stream.running


async def _wait_and_advance(session, clock):
    waiting = asyncio.create_task(session.async_wait_for_picture(5))
    await clock.advance(4)
    assert not waiting.done()
    await clock.advance(2)
    return await waiting

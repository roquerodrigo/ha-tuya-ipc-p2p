import asyncio
from unittest.mock import patch

import pytest

from custom_components.tuya_ipc_p2p.api import TuyaIpcP2pApiClient
from custom_components.tuya_ipc_p2p.streaming import (
    TuyaIpcP2pCameraSession,
    camera_session,
)

from ..conftest import CREDENTIALS, DEVICE_ID, LOCAL_KEY, eventually

IDLE_SECONDS = 0.1


@pytest.fixture(autouse=True)
def short_idle_time(monkeypatch):
    monkeypatch.setattr(camera_session, "IDLE_SHUTDOWN_SECONDS", IDLE_SECONDS)


@pytest.fixture
async def new_session(hass, cloud, camera):
    sessions = []

    def _new_session(*, keep_connected=False):
        client = TuyaIpcP2pApiClient(**CREDENTIALS, session=None)
        stream = client.create_stream(DEVICE_ID, LOCAL_KEY, 6.0)
        session = TuyaIpcP2pCameraSession(
            hass, stream, 1, keep_connected=keep_connected
        )
        sessions.append(session)
        return session

    yield _new_session
    camera.may_disconnect.set()
    for session in sessions:
        await session.async_close()


async def test_an_unused_camera_is_released(new_session, camera):
    session = new_session()
    await session.async_connect()
    await eventually(lambda: camera.session)
    await eventually(lambda: not session.stream.running)
    assert camera.session is None


async def test_a_camera_kept_connected_is_not_released(new_session, camera):
    session = new_session(keep_connected=True)
    await session.async_connect()
    async with session.async_viewing():
        pass
    await asyncio.sleep(3 * IDLE_SECONDS)
    assert camera.session is not None
    assert len(camera.sessions) == 1


async def test_using_the_camera_again_restarts_the_idle_time(new_session, camera):
    session = new_session()
    for _ in range(5):
        await session.async_connect()
        await asyncio.sleep(0.6 * IDLE_SECONDS)
    assert session.stream.running
    assert len(camera.sessions) == 1


async def test_a_viewer_keeps_the_camera_until_it_leaves(new_session, camera):
    session = new_session()
    async with session.async_viewing():
        assert session.viewer_count == 1
        await asyncio.sleep(3 * IDLE_SECONDS)
        assert camera.session is not None
    assert session.viewer_count == 0
    await eventually(lambda: not session.stream.running)


async def test_concurrent_uses_connect_once(new_session, camera):
    session = new_session()
    await asyncio.gather(*(session.async_connect() for _ in range(10)))
    await eventually(lambda: camera.session)
    assert len(camera.sessions) == 1


async def test_a_use_during_a_release_connects_again(new_session, camera):
    session = new_session()
    await session.async_connect()
    await eventually(lambda: camera.session)
    first = camera.session
    camera.may_disconnect.clear()
    await eventually(first.ended.is_set)

    use = asyncio.create_task(session.async_connect())
    await asyncio.sleep(0)
    camera.may_disconnect.set()
    await use
    await eventually(lambda: camera.session not in (None, first))


async def test_a_slow_release_does_not_disconnect_who_arrived_meanwhile(
    new_session, camera
):
    session = new_session()
    await session.async_connect()
    await eventually(lambda: camera.session)
    first = camera.session
    camera.may_disconnect.clear()
    await eventually(first.ended.is_set)

    async def _view():
        async with session.async_viewing():
            await asyncio.sleep(5 * IDLE_SECONDS)
            return camera.session

    viewer = asyncio.create_task(_view())
    # The idle time of the new viewer also ends while the first release goes on.
    await asyncio.sleep(2 * IDLE_SECONDS)
    camera.may_disconnect.set()
    assert await viewer is not None
    assert len(camera.sessions) == 2


async def test_closing_interrupts_a_viewer(new_session, camera):
    session = new_session()
    reached = []

    async def _view():
        async with session.async_viewing():
            reached.append("viewing")
            await asyncio.Event().wait()
        reached.append("left")

    viewer = asyncio.create_task(_view())
    await eventually(lambda: camera.session)
    await session.async_close()
    async with asyncio.timeout(1):
        await viewer
    assert reached == ["viewing", "left"]
    assert session.viewer_count == 0
    assert session._cancel_idle_release is None
    assert camera.session is None


async def test_closing_interrupts_who_waits_for_the_first_frame(new_session, camera):
    session = new_session()

    async def _view():
        async with session.async_viewing():
            return await session.async_wait_for_picture(60)

    viewer = asyncio.create_task(_view())
    await eventually(lambda: camera.session)
    await session.async_close()
    async with asyncio.timeout(1):
        assert await viewer is None


async def test_a_closed_session_never_connects_again(new_session, camera):
    session = new_session()
    await session.async_close()
    await session.async_connect()
    async with session.async_viewing():
        await asyncio.sleep(1)
        pytest.fail("a closed session let a viewer in")
    assert not session.stream.running
    assert camera.sessions == []


async def test_closing_twice_waits_for_the_release(new_session, camera):
    session = new_session()
    await session.async_connect()
    await eventually(lambda: camera.session)
    camera.may_disconnect.clear()
    closing = [asyncio.create_task(session.async_close()) for _ in range(2)]
    await asyncio.sleep(0.05)
    assert not any(task.done() for task in closing)
    camera.may_disconnect.set()
    await asyncio.gather(*closing)
    assert camera.session is None


async def test_a_viewer_that_is_cancelled_leaves(new_session, camera):
    session = new_session()

    async def _view():
        async with session.async_viewing():
            await asyncio.Event().wait()

    viewer = asyncio.create_task(_view())
    await eventually(lambda: camera.session)
    viewer.cancel()
    with pytest.raises(asyncio.CancelledError):
        await viewer
    assert session.viewer_count == 0
    await eventually(lambda: not session.stream.running)


async def test_a_timeout_of_the_viewer_is_not_hidden(new_session):
    with pytest.raises(TimeoutError):
        async with new_session().async_viewing():
            raise TimeoutError


async def test_a_failed_release_is_logged(new_session, camera, caplog):
    session = new_session()
    await session.async_connect()
    await eventually(lambda: camera.session)
    with patch.object(session.stream, "async_stop", side_effect=OSError("broken pipe")):
        await eventually(lambda: "Failed to release camera 1" in caplog.text)
    assert "broken pipe" in caplog.text


async def test_a_release_that_hangs_does_not_hang_the_unload(
    new_session, camera, monkeypatch, caplog
):
    monkeypatch.setattr(camera_session, "RELEASE_TIMEOUT_SECONDS", 0.1)
    session = new_session(keep_connected=True)
    await session.async_connect()
    await eventually(lambda: camera.session)
    camera.may_disconnect.clear()
    async with asyncio.timeout(1):
        await session.async_close()
    assert "Failed to release camera 1: no answer in 0.1 s" in caplog.text


async def test_the_log_does_not_identify_the_camera(new_session, camera, caplog):
    session = new_session()
    await session.async_connect()
    await eventually(lambda: camera.session)
    session.adopt_local_key("rotated-key")
    await eventually(lambda: not session.stream.running)
    messages = [
        record.getMessage()
        for record in caplog.records
        if record.name.startswith("custom_components")
    ]
    assert len(messages) == 3
    assert not [text for text in messages if DEVICE_ID in text or "-key" in text]


async def test_a_rotated_key_is_used_from_the_next_connection_on(new_session, camera):
    session = new_session(keep_connected=True)
    await session.async_connect()
    await eventually(lambda: camera.session)
    session.adopt_local_key("rotated-key")
    camera.drop()
    await eventually(lambda: len(camera.sessions) == 2)
    assert [item.local_key for item in camera.sessions] == [LOCAL_KEY, "rotated-key"]

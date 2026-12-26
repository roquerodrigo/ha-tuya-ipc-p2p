from datetime import timedelta
from types import SimpleNamespace

import pytest
from homeassistant.config_entries import SOURCE_REAUTH
from homeassistant.const import STATE_UNAVAILABLE
from pytest_homeassistant.common import async_fire_time_changed
from tuya_ipc_p2p_sdk import (
    TuyaIpcP2pAuthenticationError,
    TuyaIpcP2pConnectionError,
    TuyaIpcP2pProtocolError,
)

from custom_components.tuya_ipc_p2p.const import FAILURE_GRACE_PERIOD
from custom_components.tuya_ipc_p2p.coordinators import (
    TuyaIpcP2pCameraStatesCoordinator,
    camera_states_coordinator,
)

from ..conftest import CAMERA_ENTITY, DEVICE_ID, eventually

OFFLINE = TuyaIpcP2pConnectionError("Failed to call the gateway: timed out")


@pytest.fixture
def poll(hass, freezer, loaded_entry):
    async def _poll(after: timedelta = timedelta(0)) -> str:
        freezer.tick(after)
        await loaded_entry.runtime_data.coordinator.async_refresh()
        await hass.async_block_till_done()
        return hass.states.get(CAMERA_ENTITY).state

    return _poll


async def test_the_poll_reads_the_configured_cameras(loaded_entry):
    states = loaded_entry.runtime_data.coordinator.data
    assert list(states) == [DEVICE_ID]
    assert states[DEVICE_ID].name == "Feeder"
    assert states[DEVICE_ID].online is True


def test_the_grace_period():
    assert timedelta(minutes=5) == FAILURE_GRACE_PERIOD


async def test_a_short_outage_keeps_the_last_states(poll, cloud):
    cloud.list_error = OFFLINE
    assert await poll() != STATE_UNAVAILABLE
    assert await poll(FAILURE_GRACE_PERIOD - timedelta(seconds=1)) != STATE_UNAVAILABLE


async def test_a_long_outage_ends_on_the_next_successful_poll(poll, cloud):
    cloud.list_error = OFFLINE
    await poll()
    assert await poll(FAILURE_GRACE_PERIOD) == STATE_UNAVAILABLE
    cloud.list_error = None
    assert await poll(timedelta(minutes=1)) != STATE_UNAVAILABLE
    cloud.list_error = OFFLINE
    assert await poll(timedelta(minutes=1)) != STATE_UNAVAILABLE


@pytest.mark.parametrize(
    ("exception", "level"),
    [(OFFLINE, "INFO"), (TuyaIpcP2pProtocolError("not JSON"), "ERROR")],
)
async def test_an_unreachable_cloud_is_not_logged_as_an_error(
    poll, cloud, caplog, exception, level
):
    cloud.list_error = exception
    await poll()
    await poll(FAILURE_GRACE_PERIOD)
    [record] = [
        r
        for r in caplog.records
        if str(exception) in r.getMessage() and r.levelname != "DEBUG"
    ]
    assert record.levelname == level
    assert "Failed to update the cameras of the account" in record.getMessage()


async def test_rejected_credentials_start_reauth_at_once(hass, poll, cloud):
    cloud.list_error = TuyaIpcP2pAuthenticationError("Failed to log in: rejected")
    assert await poll() == STATE_UNAVAILABLE
    [flow] = hass.config_entries.flow.async_progress()
    assert flow["context"]["source"] == SOURCE_REAUTH


async def test_an_outage_of_the_cloud_does_not_stop_the_video(
    cloud, live_camera, loaded_entry, monkeypatch
):
    monkeypatch.setattr(camera_states_coordinator, "FAILURE_GRACE_PERIOD", timedelta(0))
    cloud.list_error = OFFLINE
    coordinator = loaded_entry.runtime_data.coordinator
    await coordinator.async_refresh()
    assert not coordinator.last_update_success
    delivered = live_camera.session.frame_count
    await eventually(lambda: live_camera.session.frame_count > delivered)
    assert len(live_camera.sessions) == 1


async def test_a_rotated_local_key_reaches_the_next_connection(loaded_entry, camera):
    await eventually(lambda: camera.session)
    camera.local_key = "rotated-key"
    await loaded_entry.runtime_data.coordinator.async_refresh()
    camera.drop()
    await eventually(lambda: len(camera.sessions) == 2)
    assert camera.sessions[-1].local_key == "rotated-key"


async def test_the_entry_polls_on_its_interval(hass, freezer, loaded_entry, cloud):
    polls = cloud.polls
    freezer.tick(loaded_entry.runtime_data.coordinator.update_interval * 1.1)
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert cloud.polls == polls + 1


async def test_the_coordinator_knows_its_entry_outside_of_a_setup(hass, config_entry):
    coordinator = TuyaIpcP2pCameraStatesCoordinator(
        hass, config_entry, SimpleNamespace(), {}, timedelta(minutes=5)
    )
    assert coordinator.config_entry is config_entry

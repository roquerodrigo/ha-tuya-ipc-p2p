import json

import pytest
from homeassistant.components.camera import async_get_stream_source
from tuya_ipc_p2p_sdk import TuyaIpcP2pConnectionError

from custom_components.tuya_ipc_p2p.diagnostics import (
    async_get_config_entry_diagnostics,
)

from .conftest import CAMERA_ENTITY, DEVICE_ID, ENTRY_DATA, JPEG, LOCAL_KEY

SECRETS = [
    ENTRY_DATA["email"],
    ENTRY_DATA["password"],
    f'"{ENTRY_DATA["country_code"]}"',
    DEVICE_ID,
    LOCAL_KEY,
    "Feeder",
    "test-sid",
    "test-ecode",
    "test-uid",
]


async def test_diagnostics_hold_no_secret_or_identifier(
    hass, loaded_entry, live_camera, socket_enabled
):
    url = await async_get_stream_source(hass, CAMERA_ENTITY)
    diagnostics = await async_get_config_entry_diagnostics(hass, loaded_entry)
    dump = json.dumps(diagnostics)
    token = url.rpartition("/")[2]
    assert not [value for value in [*SECRETS, token] if value in dump]
    assert diagnostics["entry"]["data"]["region"] == "us"


async def test_diagnostics_describe_each_camera(hass, loaded_entry, live_camera):
    diagnostics = await async_get_config_entry_diagnostics(hass, loaded_entry)
    assert diagnostics["cameras"] == [
        {
            "listed": True,
            "online": True,
            "running": True,
            "streaming": True,
            "needs_power_cycle": False,
            "motion_detected": False,
            "viewer_count": 0,
            "last_frame_bytes": len(JPEG),
        }
    ]


async def test_diagnostics_of_a_camera_the_account_does_not_list(
    hass, loaded_entry, cloud
):
    cloud.cameras = {}
    await loaded_entry.runtime_data.coordinator.async_refresh()
    [camera] = (await async_get_config_entry_diagnostics(hass, loaded_entry))["cameras"]
    assert (camera["listed"], camera["online"]) == (False, None)
    assert camera["last_frame_bytes"] is None


@pytest.mark.parametrize("error", [TuyaIpcP2pConnectionError("timed out")])
async def test_diagnostics_of_an_entry_that_failed_to_load(
    hass, config_entry, cloud, error
):
    cloud.list_error = error
    await hass.config_entries.async_setup(config_entry.entry_id)
    diagnostics = await async_get_config_entry_diagnostics(hass, config_entry)
    assert diagnostics["cameras"] is None

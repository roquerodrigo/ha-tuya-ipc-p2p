from dataclasses import replace

import pytest
from homeassistant.helpers import device_registry as dr

from custom_components.tuya_ipc_p2p.const import DOMAIN

from ..conftest import DEVICE_ID


@pytest.fixture
def device(hass, loaded_entry):
    return lambda: dr.async_get(hass).async_get_device_by_identifier(
        (DOMAIN, DEVICE_ID), loaded_entry.entry_id
    )


async def test_a_renamed_camera_renames_its_device(loaded_entry, camera, device):
    assert device().name == "Feeder"
    camera.name = "Garden"
    await loaded_entry.runtime_data.coordinator.async_refresh()
    assert device().name == "Garden"


async def test_the_name_the_user_gave_is_kept(hass, loaded_entry, camera, device):
    dr.async_get(hass).async_update_device(device().id, name_by_user="Mine")
    camera.name = "Garden"
    await loaded_entry.runtime_data.coordinator.async_refresh()
    assert device().name_by_user == "Mine"


async def test_a_device_the_user_deleted_is_not_an_error(
    hass, loaded_entry, camera, device, caplog
):
    dr.async_get(hass).async_remove_device(device().id)
    camera.name = "Garden"
    await loaded_entry.runtime_data.coordinator.async_refresh()
    assert device() is None
    assert loaded_entry.runtime_data.coordinator.last_update_success


async def test_an_unloaded_entry_changes_no_device(hass, loaded_entry, device):
    coordinator = loaded_entry.runtime_data.coordinator
    renamed = replace(coordinator.data[DEVICE_ID], name="Garden")
    await hass.config_entries.async_unload(loaded_entry.entry_id)
    coordinator.async_set_updated_data({DEVICE_ID: renamed})
    assert device().name == "Feeder"

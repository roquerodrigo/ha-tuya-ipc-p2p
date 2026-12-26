from homeassistant.config_entries import ConfigEntryState
from homeassistant.data_entry_flow import FlowResultType

from custom_components.tuya_ipc_p2p.const import DEFAULT_SCAN_INTERVAL_SECONDS

from ..conftest import DEVICE_ID, eventually

NEW_OPTIONS = {
    "keep_connected": False,
    "motion_sensitivity": 3.0,
    "scan_interval": 120.0,
}


async def test_the_form_starts_with_the_defaults(hass, loaded_entry):
    result = await hass.config_entries.options.async_init(loaded_entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    assert result["data_schema"]({}) == {
        "keep_connected": True,
        "motion_sensitivity": 6.0,
        "scan_interval": DEFAULT_SCAN_INTERVAL_SECONDS,
    }


async def test_new_options_reload_the_entry_once(hass, loaded_entry, cloud, camera):
    await eventually(lambda: camera.session)
    flow = await hass.config_entries.options.async_init(loaded_entry.entry_id)
    polls = cloud.polls
    result = await hass.config_entries.options.async_configure(
        flow["flow_id"], NEW_OPTIONS
    )
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert loaded_entry.options == NEW_OPTIONS
    assert loaded_entry.state is ConfigEntryState.LOADED
    assert cloud.polls == polls + 1
    coordinator = loaded_entry.runtime_data.coordinator
    assert coordinator.update_interval.total_seconds() == 120
    # No longer kept connected, and released by the reload.
    assert camera.session is None

    flow = await hass.config_entries.options.async_init(loaded_entry.entry_id)
    assert flow["data_schema"]({}) == NEW_OPTIONS


async def test_the_sensitivity_reaches_the_detector(hass, loaded_entry):
    hass.config_entries.async_update_entry(
        loaded_entry, options={"motion_sensitivity": 12.0}
    )
    await hass.config_entries.async_reload(loaded_entry.entry_id)
    stream = loaded_entry.runtime_data.sessions[DEVICE_ID].stream
    assert stream._motion._sensitivity == 12.0

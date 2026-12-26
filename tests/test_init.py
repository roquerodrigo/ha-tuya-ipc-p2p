import pytest
from homeassistant.config_entries import SOURCE_REAUTH, ConfigEntryState
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from tuya_ipc_p2p_sdk import TuyaIpcP2pAuthenticationError, TuyaIpcP2pConnectionError

from custom_components.tuya_ipc_p2p import (
    async_remove_config_entry_device,
    async_unload_entry,
)
from custom_components.tuya_ipc_p2p.const import DEFAULT_SCAN_INTERVAL_SECONDS, DOMAIN

from .conftest import CREDENTIALS, DEVICE_ID, eventually


async def test_setup_signs_in_with_the_account_of_the_entry(loaded_entry, cloud):
    assert loaded_entry.state is ConfigEntryState.LOADED
    assert cloud.logins == [tuple(CREDENTIALS.values())]


async def test_setup_creates_two_entities_per_camera(hass, loaded_entry):
    entities = er.async_entries_for_config_entry(
        er.async_get(hass), loaded_entry.entry_id
    )
    assert {item.domain for item in entities} == {"binary_sensor", "camera"}
    assert len(entities) == 2


async def test_unload_releases_the_camera(hass, loaded_entry, camera):
    await eventually(lambda: camera.session)
    assert await hass.config_entries.async_unload(loaded_entry.entry_id)
    assert loaded_entry.state is ConfigEntryState.NOT_LOADED
    assert camera.session is None


async def test_unload_closes_the_client(hass, loaded_entry, cloud):
    await hass.config_entries.async_unload(loaded_entry.entry_id)
    assert cloud.closed_clients == 1


async def test_the_camera_is_released_when_the_platforms_do_not_unload(
    hass, loaded_entry, camera, monkeypatch
):
    await eventually(lambda: camera.session)

    async def _fail(_entry, _platforms):
        return False

    monkeypatch.setattr(hass.config_entries, "async_unload_platforms", _fail)
    with monkeypatch.context() as patched:
        # What Home Assistant runs after an unload, so that only the unload counts.
        patched.setattr(loaded_entry, "_on_unload", [])
        await async_unload_entry(hass, loaded_entry)
    assert camera.session is None


async def test_a_reload_connects_only_after_the_release(hass, loaded_entry, camera):
    await eventually(lambda: camera.session)
    assert await hass.config_entries.async_reload(loaded_entry.entry_id)
    await eventually(lambda: camera.session)
    assert len(camera.sessions) == 2


async def test_setup_retries_when_the_cloud_is_unreachable(
    hass, config_entry, cloud, camera
):
    cloud.list_error = TuyaIpcP2pConnectionError("timed out")
    await hass.config_entries.async_setup(config_entry.entry_id)
    assert config_entry.state is ConfigEntryState.SETUP_RETRY
    assert "timed out" in config_entry.reason
    assert camera.sessions == []
    assert cloud.closed_clients == 1

    cloud.list_error = None
    assert await hass.config_entries.async_reload(config_entry.entry_id)
    await hass.config_entries.async_unload(config_entry.entry_id)


async def test_setup_starts_reauth_when_the_credentials_are_rejected(
    hass, config_entry, cloud
):
    cloud.login_error = TuyaIpcP2pAuthenticationError("Failed to log in: rejected")
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    assert config_entry.state is ConfigEntryState.SETUP_ERROR
    assert "The Tuya cloud rejected the stored credentials" in config_entry.reason
    [flow] = hass.config_entries.flow.async_progress()
    assert flow["context"]["source"] == SOURCE_REAUTH


async def test_a_platform_that_fails_releases_the_camera(
    hass, config_entry, cloud, camera, monkeypatch
):
    async def _fail(entry, _platforms):
        await entry.runtime_data.sessions[DEVICE_ID].async_connect()
        await eventually(lambda: camera.session)
        message = "platform not found"
        raise ImportError(message)

    monkeypatch.setattr(hass.config_entries, "async_forward_entry_setups", _fail)
    assert not await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    assert config_entry.state is ConfigEntryState.SETUP_ERROR
    assert camera.session is None


@pytest.mark.parametrize(
    ("options", "seconds"),
    [({}, DEFAULT_SCAN_INTERVAL_SECONDS), ({"scan_interval": 90.0}, 90)],
)
async def test_polling_interval(loaded_entry, seconds):
    interval = loaded_entry.runtime_data.coordinator.update_interval
    assert interval.total_seconds() == seconds


async def test_a_configured_camera_cannot_be_removed(hass, loaded_entry):
    device = dr.async_get(hass).async_get_device_by_identifier(
        (DOMAIN, DEVICE_ID), loaded_entry.entry_id
    )
    assert not await async_remove_config_entry_device(hass, loaded_entry, device)
    await hass.config_entries.async_unload(loaded_entry.entry_id)
    assert not await async_remove_config_entry_device(hass, loaded_entry, device)


async def test_a_stale_camera_can_be_removed_even_when_unloaded(hass, loaded_entry):
    stale = dr.async_get(hass).async_get_or_create(
        config_entry_id=loaded_entry.entry_id,
        identifiers={(DOMAIN, "camera-that-went-away")},
    )
    assert await async_remove_config_entry_device(hass, loaded_entry, stale)
    await hass.config_entries.async_unload(loaded_entry.entry_id)
    assert await async_remove_config_entry_device(hass, loaded_entry, stale)

"""
Contract with the installations that already exist.

Nothing here can change without a migration: these are identifiers stored in the
registries of Home Assistant, and the states and attributes automations read.
"""

import asyncio
from unittest.mock import patch

import pytest
from homeassistant.components.camera import async_get_stream_source
from homeassistant.config_entries import ConfigEntryState
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant.common import MockConfigEntry

from .tuya_cloud import FakeCamera, FakeCloud, FakeSession

DEVICE_ID = "bf00000000000000000001"
LOCAL_KEY = "test-local-key-1"
DATA = {
    "email": "jane.doe@example.com",
    "password": "test-password",
    "country_code": "1",
    "region": "eu",
    "cameras": [{"device_id": DEVICE_ID, "name": "Porch", "local_key": LOCAL_KEY}],
}
OPTIONS = {"keep_connected": True, "motion_sensitivity": 6.0, "scan_interval": 300.0}

CAMERA = "camera.camera_of_the_porch"
MOTION = "binary_sensor.porch_motion"


@pytest.fixture
def camera():
    return FakeCamera(DEVICE_ID, "Porch", LOCAL_KEY)


@pytest.fixture
async def existing_entry(hass, camera):
    """Return an entry of a previous version, with an entity the user renamed."""
    cloud = FakeCloud(camera)
    entry = MockConfigEntry(
        domain="tuya_ipc_p2p",
        title="jane.doe@example.com",
        data=DATA,
        options=OPTIONS,
        unique_id="jane_doe_example_com",
        version=1,
    )
    entry.add_to_hass(hass)
    er.async_get(hass).async_get_or_create(
        "camera",
        "tuya_ipc_p2p",
        f"{DEVICE_ID}_camera",
        config_entry=entry,
        suggested_object_id="camera_of_the_porch",
    )
    with (
        patch("tuya_ipc_p2p_sdk.client.GatewayClient", cloud.gateway),
        patch("tuya_ipc_p2p_sdk.client.CameraStream", cloud.camera_stream),
        patch("tuya_ipc_p2p_sdk.camera_stream.StreamSession", FakeSession),
    ):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        async with asyncio.timeout(5):
            while camera.session is None:
                await asyncio.sleep(0.01)
        yield entry
        await hass.config_entries.async_unload(entry.entry_id)


async def test_the_entry_still_loads(existing_entry):
    assert existing_entry.state is ConfigEntryState.LOADED
    assert (existing_entry.version, existing_entry.minor_version) == (1, 1)
    assert existing_entry.unique_id == "jane_doe_example_com"
    assert existing_entry.title == "jane.doe@example.com"
    assert existing_entry.data == DATA
    assert existing_entry.options == OPTIONS
    interval = existing_entry.runtime_data.coordinator.update_interval
    assert interval.total_seconds() == 300


async def test_entities_keep_their_identity(hass, existing_entry):
    registry = er.async_get(hass)
    assert {
        (item.entity_id, item.unique_id, item.translation_key, item.entity_category)
        for item in er.async_entries_for_config_entry(registry, existing_entry.entry_id)
    } == {
        (CAMERA, f"{DEVICE_ID}_camera", None, None),
        (MOTION, f"{DEVICE_ID}_motion", "motion", None),
    }


async def test_the_device_keeps_its_identity(hass, existing_entry):
    [device] = dr.async_entries_for_config_entry(
        dr.async_get(hass), existing_entry.entry_id
    )
    assert device.identifiers == {("tuya_ipc_p2p", DEVICE_ID)}
    assert device.connections == set()
    assert (device.name, device.manufacturer, device.model, device.serial_number) == (
        "Porch",
        "Tuya",
        "IPC camera (native P2P)",
        DEVICE_ID,
    )


async def test_states_and_attributes(hass, existing_entry, camera):
    assert hass.states.get(CAMERA).state == "idle"
    assert hass.states.get(MOTION).state == "unavailable"

    camera.deliver(b"frame")
    expected = {
        CAMERA: (
            "streaming",
            {
                "attribution": "Data provided by the Tuya cloud",
                "friendly_name": "Porch",
                "supported_features": 2,
            },
        ),
        MOTION: (
            "off",
            {
                "attribution": "Data provided by the Tuya cloud",
                "device_class": "motion",
                "friendly_name": "Porch Motion",
                "icon": "mdi:motion-sensor-off",
            },
        ),
    }
    for entity_id, (value, attributes) in expected.items():
        state = hass.states.get(entity_id)
        assert state.state == value
        assert {name: state.attributes.get(name) for name in attributes} == attributes


async def test_the_stream_source_is_on_the_loopback(
    hass, existing_entry, socket_enabled
):
    source = await async_get_stream_source(hass, CAMERA)
    assert source.startswith("http://127.0.0.1:")

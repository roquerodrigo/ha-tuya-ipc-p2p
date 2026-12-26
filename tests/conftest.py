import asyncio
import copy
from base64 import b64decode
from typing import TYPE_CHECKING
from unittest.mock import patch

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.setup import async_setup_component
from pytest_homeassistant.common import MockConfigEntry

from custom_components.tuya_ipc_p2p.const import DOMAIN

from .fake_ffmpeg import FakeFfmpeg
from .frozen_clock import FrozenClock
from .tuya_cloud import FakeCamera, FakeCloud, FakeSession

if TYPE_CHECKING:
    from collections.abc import Generator

DEVICE_ID = "eb32bf0cd7c898317cxwf9"
LOCAL_KEY = "0123456789abcdef"

JPEG = b64decode(
    "/9j/4AAQSkZJRgABAgAAAQABAAD//gAQTGF2YzYyLjI4LjEwMgD/2wBDAAgoKC8oLzc3Nzc3"
    "N0E8QUNDQ0FBQUFDQ0NISEhVVVVISEhDQ0hIUFBVVVxfXFdXVVdfX2RkZHh4c3OMjJGsrM//"
    "xABKAAEAAAAAAAAAAAAAAAAAAAAAAQEAAAAAAAAAAAAAAAAAAAAAEAEAAAAAAAAAAAAAAAAA"
    "AAAAEQEAAAAAAAAAAAAAAAAAAAAA/8AAEQgAMABAAwEiAAIRAAMRAP/aAAwDAQACEQMRAD8A"
    "AAAAAAAAAAAAAAAAAAAAAAAA/9k="
)

CREDENTIALS = {
    "email": "user@example.com",
    "password": "hunter2",
    "country_code": "55",
    "region": "us",
}
ENTRY_DATA = {
    **CREDENTIALS,
    "cameras": [{"device_id": DEVICE_ID, "name": "Feeder", "local_key": LOCAL_KEY}],
}
UNIQUE_ID = "user_example_com"

CAMERA_ENTITY = "camera.feeder"
MOTION_ENTITY = "binary_sensor.feeder_motion"


async def eventually(condition, timeout_seconds=5):
    """Wait for what a task, a connection or a process does on its own."""
    async with asyncio.timeout(timeout_seconds):
        while not condition():
            await asyncio.sleep(0.01)


@pytest.fixture(autouse=True)
def fail_on_deprecated_usage(caplog) -> Generator:
    yield
    assert not [
        record.getMessage()
        for phase in ("setup", "call")
        for record in caplog.get_records(phase)
        if record.name == "homeassistant.helpers.frame"
    ]


@pytest.fixture
def clock(freezer) -> FrozenClock:
    """Stop the clock, which only moves when the test says so."""
    return FrozenClock(freezer)


@pytest.fixture
def camera() -> FakeCamera:
    return FakeCamera(DEVICE_ID, "Feeder", LOCAL_KEY)


@pytest.fixture
def cloud(camera) -> Generator:
    """Replace the network of the SDK, everywhere it is used."""
    cloud = FakeCloud(camera)
    with (
        patch("tuya_ipc_p2p_sdk.client.GatewayClient", cloud.gateway),
        patch("tuya_ipc_p2p_sdk.client.CameraStream", cloud.camera_stream),
        patch("tuya_ipc_p2p_sdk.camera_stream.StreamSession", FakeSession),
    ):
        yield cloud


@pytest.fixture
def ffmpeg(tmp_path) -> FakeFfmpeg:
    return FakeFfmpeg(tmp_path)


@pytest.fixture
def options() -> dict:
    """Return the options of the entry; a test module overrides them."""
    return {}


@pytest.fixture
async def config_entry(hass, options, ffmpeg):
    await async_setup_component(
        hass, "ffmpeg", {"ffmpeg": {"ffmpeg_bin": str(ffmpeg.path)}}
    )
    entry = MockConfigEntry(
        domain=DOMAIN,
        title=ENTRY_DATA["email"],
        data=copy.deepcopy(ENTRY_DATA),
        options=options,
        unique_id=UNIQUE_ID,
    )
    entry.add_to_hass(hass)
    return entry


@pytest.fixture
async def loaded_entry(hass, config_entry, cloud):
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    yield config_entry
    if config_entry.state is ConfigEntryState.LOADED:
        await hass.config_entries.async_unload(config_entry.entry_id)


@pytest.fixture
async def live_camera(loaded_entry, camera) -> FakeCamera:
    """Return the camera of a loaded entry once it is connected and filming."""
    camera.filming = JPEG
    await loaded_entry.runtime_data.sessions[DEVICE_ID].async_connect()
    await eventually(lambda: camera.session is not None and camera.session.frame_count)
    return camera

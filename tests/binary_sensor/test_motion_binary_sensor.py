import pytest
from homeassistant.const import STATE_OFF, STATE_ON, STATE_UNAVAILABLE
from homeassistant.helpers import entity_registry as er

from ..conftest import DEVICE_ID, MOTION_ENTITY, eventually

QUIET = bytes(1000)
MOVING = (bytes(2000), bytes(1000), bytes(2000))


@pytest.fixture
async def motion(hass, loaded_entry, camera):
    """Return the state of the sensor after the camera learned a quiet scene."""
    await eventually(lambda: camera.session)
    for _ in range(10):
        camera.deliver(QUIET)
    return lambda: hass.states.get(MOTION_ENTITY)


async def test_identity(hass, loaded_entry):
    entity = er.async_get(hass).async_get(MOTION_ENTITY)
    assert entity.unique_id == f"{DEVICE_ID}_motion"
    assert entity.translation_key == "motion"


async def test_motion_is_unavailable_until_frames_arrive(hass, loaded_entry):
    assert hass.states.get(MOTION_ENTITY).state == STATE_UNAVAILABLE


async def test_a_quiet_scene(motion):
    assert motion().state == STATE_OFF
    assert motion().attributes["icon"] == "mdi:motion-sensor-off"


async def test_a_moving_scene(motion, camera):
    for frame in MOVING:
        camera.deliver(frame)
    assert motion().state == STATE_ON
    assert motion().attributes["icon"] == "mdi:motion-sensor"


async def test_motion_is_unavailable_when_the_camera_drops(motion, camera):
    camera.drop()
    await eventually(lambda: motion().state == STATE_UNAVAILABLE)


async def test_motion_is_unavailable_when_the_account_reports_it_offline(
    hass, motion, loaded_entry, camera
):
    camera.online = False
    await loaded_entry.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()
    assert motion().state == STATE_UNAVAILABLE

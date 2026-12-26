"""A camera that has stopped answering is reported where the user looks."""

import pytest
from homeassistant.helpers import issue_registry as ir

from custom_components.tuya_ipc_p2p.const import DOMAIN

from ..conftest import DEVICE_ID, eventually


@pytest.fixture
def issue(hass, loaded_entry):
    issue_id = f"{loaded_entry.entry_id}_{DEVICE_ID}_needs_power_cycle"
    return lambda: ir.async_get(hass).async_get_issue(DOMAIN, issue_id)


async def _refuse_every_connection(camera):
    await eventually(lambda: camera.session)
    camera.busy = True
    camera.drop()


async def test_a_camera_that_refuses_every_connection_raises_an_issue(issue, camera):
    await _refuse_every_connection(camera)
    await eventually(issue)
    assert issue().translation_key == "needs_power_cycle"
    assert issue().translation_placeholders == {"camera": "Feeder"}
    assert not issue().is_fixable


async def test_a_camera_that_answers_again_withdraws_the_issue(issue, camera):
    await _refuse_every_connection(camera)
    await eventually(issue)
    camera.busy = False
    await eventually(lambda: camera.session)
    camera.deliver(b"frame")
    camera.drop()
    await eventually(lambda: issue() is None)


async def test_frames_and_motion_raise_nothing(issue, camera):
    await eventually(lambda: camera.session)
    camera.deliver(b"frame")
    assert issue() is None


async def test_unloading_the_entry_withdraws_the_issue(
    hass, loaded_entry, issue, camera
):
    await _refuse_every_connection(camera)
    await eventually(issue)
    await hass.config_entries.async_unload(loaded_entry.entry_id)
    assert issue() is None

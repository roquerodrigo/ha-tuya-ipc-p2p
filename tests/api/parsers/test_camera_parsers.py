from tuya_ipc_p2p_sdk import TuyaDevice

from custom_components.tuya_ipc_p2p.api.parsers import (
    parse_camera_config,
    parse_camera_state,
)
from custom_components.tuya_ipc_p2p.models import TuyaIpcP2pCameraState

DEVICE = TuyaDevice("cam-1", "Porch", "sp", "test-local-key-1", online=False)


def test_what_is_persisted_of_a_camera():
    assert parse_camera_config(DEVICE) == {
        "device_id": "cam-1",
        "name": "Porch",
        "local_key": "test-local-key-1",
    }


def test_the_state_of_a_camera():
    assert parse_camera_state(DEVICE) == TuyaIpcP2pCameraState(
        name="Porch", online=False, local_key="test-local-key-1"
    )


def test_the_key_is_not_printed():
    assert "test-local-key-1" not in repr(parse_camera_state(DEVICE))

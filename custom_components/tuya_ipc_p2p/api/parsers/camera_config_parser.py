"""Parser of a camera to be persisted."""

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from tuya_ipc_p2p_sdk import TuyaDevice

    from ...models import TuyaIpcP2pCameraConfig


def parse_camera_config(device: TuyaDevice) -> TuyaIpcP2pCameraConfig:
    """Return what the config entry persists of a device."""
    return {
        "device_id": device.device_id,
        "name": device.name,
        "local_key": device.local_key,
    }

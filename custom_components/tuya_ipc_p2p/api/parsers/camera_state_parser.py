"""Parser of what the account knows about a camera."""

from typing import TYPE_CHECKING

from ...models import TuyaIpcP2pCameraState

if TYPE_CHECKING:
    from tuya_ipc_p2p_sdk import TuyaDevice


def parse_camera_state(device: TuyaDevice) -> TuyaIpcP2pCameraState:
    """Return the state of a device of the account's list."""
    return TuyaIpcP2pCameraState(
        name=device.name, online=device.online, local_key=device.local_key
    )

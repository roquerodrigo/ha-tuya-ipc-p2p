"""What the account knows about one camera."""

from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class TuyaIpcP2pCameraState:
    """What the account's device list reports about one configured camera."""

    name: str
    online: bool
    local_key: str = field(repr=False)

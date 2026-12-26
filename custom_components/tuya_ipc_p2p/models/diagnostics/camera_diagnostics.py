"""Camera section of the diagnostics dump."""

from typing import TypedDict


class TuyaIpcP2pCameraDiagnostics(TypedDict):
    """What is known about one camera, without anything that identifies it."""

    listed: bool
    online: bool | None
    running: bool
    streaming: bool
    needs_power_cycle: bool
    motion_detected: bool
    viewer_count: int
    last_frame_bytes: int | None

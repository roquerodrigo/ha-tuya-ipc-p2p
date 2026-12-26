"""Payload of the diagnostics dump."""

from typing import TYPE_CHECKING, TypedDict

if TYPE_CHECKING:
    from .camera_diagnostics import TuyaIpcP2pCameraDiagnostics
    from .diagnostics_entry import TuyaIpcP2pDiagnosticsEntry


class TuyaIpcP2pDiagnosticsPayload(TypedDict):
    """Payload of the diagnostics dump."""

    entry: TuyaIpcP2pDiagnosticsEntry
    cameras: list[TuyaIpcP2pCameraDiagnostics] | None

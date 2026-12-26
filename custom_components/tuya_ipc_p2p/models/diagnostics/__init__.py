"""Models of the diagnostics dump."""

from .camera_diagnostics import TuyaIpcP2pCameraDiagnostics
from .diagnostics_entry import TuyaIpcP2pDiagnosticsEntry
from .diagnostics_payload import TuyaIpcP2pDiagnosticsPayload

__all__ = [
    "TuyaIpcP2pCameraDiagnostics",
    "TuyaIpcP2pDiagnosticsEntry",
    "TuyaIpcP2pDiagnosticsPayload",
]

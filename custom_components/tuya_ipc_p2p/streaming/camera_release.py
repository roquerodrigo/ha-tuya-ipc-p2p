"""Release of everything an entry holds open."""

import asyncio
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Mapping

    from .camera_session import TuyaIpcP2pCameraSession
    from .stream_server import TuyaIpcP2pStreamServer


async def async_release_cameras(
    sessions: Mapping[str, TuyaIpcP2pCameraSession],
    stream_server: TuyaIpcP2pStreamServer,
) -> None:
    """
    Disconnect every camera and stop serving; safe to call more than once.

    Both happen at the same time: closing a session is what ends its viewers, and
    the server waits for them.
    """
    await asyncio.gather(
        *(session.async_close() for session in sessions.values()),
        stream_server.async_stop(),
    )

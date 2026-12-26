"""
Stand-in for the Tuya cloud and its cameras, at the network edge of the SDK.

Only what talks to the network is replaced: the gateway of an account and the
single session of a camera. The client and the supervised stream are the ones of
the SDK, so starting, stopping, reconnecting and counting viewers follow its rules.
"""

import asyncio
import contextlib
from types import SimpleNamespace

from tuya_ipc_p2p_sdk import (
    AccountSession,
    CameraStream,
    TuyaDevice,
    TuyaIpcP2pDeviceBusyError,
)

FRAME_INTERVAL_SECONDS = 0.02


class FakeCamera:
    """One camera of the account, which serves a single client at a time."""

    def __init__(self, device_id, name, local_key, *, online=True):
        self.device_id = device_id
        self.name = name
        self.local_key = local_key
        self.online = online
        self.busy = False
        # A camera that is filming sends this frame on its own, over and over.
        self.filming = None
        self.may_disconnect = asyncio.Event()
        self.may_disconnect.set()
        self.disconnect_error = None
        self.sessions = []
        self.session = None

    @property
    def device(self):
        return TuyaDevice(
            self.device_id, self.name, "sp", self.local_key, online=self.online
        )

    def deliver(self, frame):
        """Send one frame on the open session."""
        self.session.push(frame)

    def drop(self):
        """Lose the connection of the open session."""
        self.session.ended.set()


class FakeSession:
    """Replaces the ``StreamSession`` of the SDK, one connection to one camera."""

    def __init__(self, config, _identity, _uid, on_frame):
        self.camera = config.camera
        self.local_key = config.local_key
        self.frame_count = 0
        self.ended = asyncio.Event()
        self._on_frame = on_frame
        self._closing = False

    def push(self, frame):
        self.frame_count += 1
        self._on_frame(frame)

    async def async_start(self):
        await asyncio.sleep(0)
        self.camera.sessions.append(self)
        if self.camera.busy or self.camera.session is not None:
            message = "Failed to start the session: the device refused it"
            raise TuyaIpcP2pDeviceBusyError(message)
        self.camera.session = self

    async def async_wait_closed(self):
        while not self.ended.is_set():
            if self.camera.filming is not None:
                self.push(self.camera.filming)
            with contextlib.suppress(TimeoutError):
                async with asyncio.timeout(FRAME_INTERVAL_SECONDS):
                    await self.ended.wait()
        return "relay closed"

    async def async_close(self):
        if self._closing:
            return
        self._closing = True
        self.ended.set()
        await self.camera.may_disconnect.wait()
        if self.camera.session is self:
            self.camera.session = None
        if self.camera.disconnect_error is not None:
            raise self.camera.disconnect_error


class FakeCloud:
    """An account and the cameras on it."""

    def __init__(self, *cameras):
        self.cameras = {camera.device_id: camera for camera in cameras}
        self.other_devices = []
        self.logins = []
        self.polls = 0
        self.login_error = None
        self.list_error = None
        self.stall_timeout_seconds = 60.0

    def gateway(self, region, _device_fingerprint, session):
        """Replace the ``GatewayClient`` of the SDK."""
        return FakeGateway(self, region, session)

    def camera_stream(self, *arguments, **options):
        """Build the stream of the SDK without the pauses between its sessions."""
        return CameraStream(
            *arguments,
            **{
                **options,
                "stall_timeout_seconds": self.stall_timeout_seconds,
                "retry_min_seconds": 0.01,
                "retry_max_seconds": 0.01,
                "session_cooldown_seconds": 0.0,
                "refused_retry_seconds": 0.01,
            },
        )


class FakeGateway:
    """The calls of one client to the cloud."""

    def __init__(self, cloud, region, session):
        self._cloud = cloud
        self._region = region
        self._session = session

    async def async_login(self, email, password, country_code):
        self._cloud.logins.append((email, password, country_code, self._region))
        if self._cloud.login_error is not None:
            raise self._cloud.login_error
        return AccountSession("test-sid", "test-ecode", "test-uid", "test-fingerprint")

    async def async_list_devices(self, _account):
        self._cloud.polls += 1
        if self._cloud.list_error is not None:
            raise self._cloud.list_error
        return [
            *(camera.device for camera in self._cloud.cameras.values()),
            *self._cloud.other_devices,
        ]

    async def async_discover_cameras(self, _account):
        return [camera.device for camera in self._cloud.cameras.values()]

    async def async_stream_config(self, _account, device_id, local_key):
        return SimpleNamespace(
            camera=self._cloud.cameras[device_id], local_key=local_key
        )

    def mqtt_identity(self, _account):
        return "test-identity"

    async def async_close(self):
        """Do nothing: the HTTP session belongs to Home Assistant."""

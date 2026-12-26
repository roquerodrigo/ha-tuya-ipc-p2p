# CLAUDE.md

Guidance for Claude Code (claude.ai/code) agents working in this repository.

Home Assistant integration for the **native P2P video** of Tuya IPC cameras. The
protocol itself lives in the companion SDK,
[`tuya-ipc-p2p-sdk`](https://github.com/roquerodrigo/tuya-ipc-p2p-sdk); this
repository is the Home Assistant side only — config entries, entities and the
lifecycle around them.

## Always read `CODE_STYLE.md` first

Before creating, renaming or restructuring any file/class/function, **read
[`CODE_STYLE.md`](./CODE_STYLE.md)**. It is the single source of truth for
conventions: language, file organisation, naming, typing, properties vs
`__init__`, imports, docstrings, comments, coordinator pattern, diagnostics
layout, translations, lint workflow.

For user-facing topics (entities, setup, options, troubleshooting), see
[`README.md`](./README.md).

## Verification workflow

**After every code change, always run lint then tests, in that order, before
declaring the task done.** Either run `scripts/lint` (a thin wrapper that only
chains the four commands) or run them directly:

```bash
uv run ruff format --check .
uv run ruff check .
uv run mypy
uv run pytest
```

`pytest` enforces a **90 % coverage gate**. Both gates mirror CI
(`.github/workflows/ci.yml`). Skip this only when the change literally cannot
affect lint or tests (e.g. README-only edits).

## Home Assistant version

The repository always runs on the **latest stable** Home Assistant. Check PyPI
and bump before any other change. The version is written in three places that
must be equal, and `tests/test_versions.py` fails when they are not:

1. `pyproject.toml` `[dependency-groups] dev`: `homeassistant==<X.Y.Z>`.
2. The same group: `pytest-homeassistant[bluetooth]==<X.Y.Z>`. Home Assistant
   publishes the harness with its own version number. The `bluetooth` extra pins
   `habluetooth`, which the harness patches: without it, a new lock resolves an
   incompatible release and every test fails.
3. `hacs.json`: `"homeassistant": "<X.Y.Z>"`, the minimum HACS enforces.

`pytest` and `pytest-asyncio` are not pinned directly, because the harness pins
them; `pytest-cov` is, because it does not.

A bump may also move `ha-ffmpeg` and `pyturbojpeg`, which the core `ffmpeg` and
`camera` integrations pin and the harness does not install. The same test reads
those pins from the installed Home Assistant, and Dependabot ignores both.

## Bumping the SDK

`manifest.json` pins `tuya-ipc-p2p-sdk` **exactly**, and `pyproject.toml`'s dev
group pins the same version — `tests/test_manifest.py` keeps them honest, so CI
never runs green against a version users do not have. A fix that has to reach
Home Assistant travels SDK release first, bump pull request here second.

## Architecture

### The video path does not go through the coordinator

The coordinator polls the *cloud*, not the camera. Video is pushed: each
`CameraStream` supervises its own session and calls the entities back through
`add_state_listener`. So a slow or failing poll never interrupts the video, and
the scan interval has nothing to do with the frame rate.

### One session per camera owns its connection

`TuyaIpcP2pData.sessions` holds one `TuyaIpcP2pCameraSession` per configured
camera, because the camera entity, its motion sensor and the stream server all
use the same stream. The session is the only one to start and stop the
`CameraStream` of the SDK, for two reasons that live in the SDK:

- `CameraStream.async_start` returns at once while a stop is still running, since
  the supervisor is only forgotten at the end of the stop. A start that overlaps
  a stop leaves the camera disconnected, so one lock covers both.
- `CameraStream.viewer_count` counts the readers of `async_frames` and nothing
  else, and the encoder is not one: it reads `last_frame` at its own pace.
  `TuyaIpcP2pCameraSession.viewer_count` is the one that counts everybody.

`async_viewing` keeps the camera connected while its block runs. Closing the
session expires the block, which is how an unload ends an MJPEG viewer that is
waiting for a frame that will never come (`async_frames` never ends by itself).

The sessions are closed in `async_unload_entry` whether or not the platforms
unload cleanly, on a failed setup, and on `EVENT_HOMEASSISTANT_STOP`, since
entries are not unloaded when Home Assistant stops. A camera that is never
released refuses the next offer until its own timer fires. A reload waits for the
release before it connects again.

### Discovery happens in the flow, not at setup

Discovery probes the IPC config API once per device on the account — one cloud
call each. That is too heavy for a restart, so the camera list is persisted on
the config entry and refreshed through the flow's reconfigure step. Reauth
deliberately does **not** rediscover: the cameras have not changed just because
the password did.

### Cameras serve one client at a time

While a session is up the vendor app cannot connect, and vice versa. That is
what the `keep_connected` option trades, and why the on-demand path releases the
session a minute after the last viewer leaves, whoever it was. Home Assistant
keeps the first stream URL it gets for as long as the entity exists and opens it
again without asking the entity, so the server, and not `stream_source`, is what
brings the camera up for a returning consumer.

### The stream source has to be H.264, paced, and square-pixelled

The device only ever produces MJPEG. Home Assistant's own preview and snapshots
take that as it is, but everything reached through `stream_source` is a
separate ffmpeg process, and those consumers do not accept MJPEG: the HLS
playlist comes out as `CODECS="mp4v"`, which no browser decodes, and a HomeKit
accessory ends up with nothing to show. `streaming/` therefore encodes to
H.264 over MPEG-TS on a loopback port.

It feeds the encoder at a **fixed rate**, repeating the last frame when the
camera goes quiet. A JPEG sequence carries no timestamps, so an encoder given
frames as they happen invents a rate and stream time runs several times faster
than the clock — the picture plays back at a sprint and HomeKit rejects what it
did not negotiate.

It also forces **square pixels** (`-vf setsar=1`). The camera writes a JFIF
density of 640x480 in "aspect ratio" units, which decodes as a pixel aspect
ratio of 4:3, so a 640x480 frame claims a 16:9 display and every player
stretches it. Snapshots never show the fault — an `<img>` ignores the field —
so this only ever surfaces once the stream plays, which is what makes it easy
to reintroduce.

Nothing binds a port or spawns an encoder until `stream_source` is called, and
one encoder runs per consumer rather than one shared by all: at this
resolution and frame rate an encoder is cheap, and a late joiner gets a clean
start instead of the middle of someone else's stream.

### A picture is shown for 30 seconds at most

The SDK keeps `last_frame` when a connection ends. `current_picture` of the session
hands it out for up to `FROZEN_PICTURE_LIMIT_SECONDS` after the camera sent it, and
the H.264 video ends when it returns nothing:

- **A short drop goes unnoticed.** The ffmpeg of HomeKit opens the URL once and never
  again, so ending the video on every drop would end each live view and recording.
  The SDK waits 8 seconds before it reconnects, and 11 more after a refusal, which
  is ordinary when the camera still holds the old connection.
- **A camera that connects on demand opens with its last picture**, whatever its age,
  as a snapshot does. The time counts from the start of the connection.
- **The limit is one for everybody.** It covers a dropped connection and one that is
  open and silent alike, which the SDK only calls a stall after a minute. A picture
  that ran out stays out: neither another viewer nor another connection brings it
  back, or a `stream` that keeps retrying would show it again and again.

A consumer without a picture waits for one, and gets a 503 after `WARMUP_SECONDS`.

The `stream` integration of Home Assistant opens a video that ended again, but waits
10 seconds longer after each failure. The camera entity cuts that wait short with
`Stream.update_source` when the camera is live again. That call restarts any stream,
so it is made only on one that is waiting (`available` is false).

The MJPEG viewer is different on purpose: nothing is repeated there, and the same
response goes on when the camera reconnects.

### A camera that needs a power cycle is not released

After ten refusals in a row the SDK makes an attempt every 15 minutes, since trying
more often is what keeps the camera in that state. The pause belongs to the
supervisor, and a stop followed by a start skips it. An on-demand session therefore
leaves the supervisor running while `needs_power_cycle` is true and no video
arrives, and checks again every minute. A camera with fewer refusals is released as
usual: the SDK remembers the count.

### An encoder never outlives its consumer

`TuyaIpcP2pEncoder.async_transcode` owns one ffmpeg process from start to end. It
ends when there is no picture to show, when the consumer leaves, when either side
makes no progress for `STALL_TIMEOUT_SECONDS`, or when it is cancelled, which is
what aiohttp does to a handler whose consumer disconnects (`handler_cancellation`).
`async_end_process` asks the process to leave and then kills it, reading its pipes
meanwhile: ffmpeg blocked on a full pipe cannot leave.

### `_camera_session`, not `stream`

Home Assistant's `Camera` writes an attribute named `stream` for its own stream
worker, so no attribute of the entities has that name. The stream of the SDK is
at `_camera_session.stream`.

### Entry typing

State lives on `entry.runtime_data` (auto-discarded on unload), never on
`hass.data`. Each package re-exports in its `__init__.py` what the outside uses,
and the rest of the code imports from the package. `models/` never imports
`coordinators/` or `streaming/` at runtime, only under `TYPE_CHECKING`, which is
what keeps the packages free of import cycles.

The `CONF_*` constants in `const.py` are the *option* keys, declared `Final` so
that mypy accepts them as keys of `TuyaIpcP2pOptionsData`.

### Diagnostics and logs

`diagnostics.py` redacts the account, every local key **and what identifies a
camera** (id and name). The local key encrypts the signaling and derives the
channel-0 credential, so it belongs in a dump no more than the password does. A
camera is known by its position in the entry, in the dump and in the log of the
integration alike. The SDK writes the device id in its own log lines.

### Tests

`tests/tuya_cloud.py` replaces the two classes of the SDK that touch the network,
`GatewayClient` and `StreamSession`; the client, the supervisor and the motion
detector are the real ones. Do not replace `CameraStream` with a double: the
behaviors above are exactly what a double gets wrong. `tests/fake_ffmpeg.py` is a
real child process. The `freezer` fixture stops the clock of the event loop, so
nothing that waits ever ends: use the `clock` fixture (`tests/frozen_clock.py`),
which moves the time and runs the timers, to test a limit at its real length.

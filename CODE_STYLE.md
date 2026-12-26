# Code Style Guide

Style conventions for the `ha-tuya-ipc-p2p` project. Before committing,
run `uv run ruff format --check .`, `uv run ruff check .` and
`uv run mypy` — all must exit cleanly.
`uv run pytest` (with the 90 % coverage gate) follows.

**Always read this file before adding or restructuring code.**

## Language

- Code is written in **English**: file names, class names, function names,
  variable names, dictionary keys, identifier strings.
- The conversation language with the user can be Portuguese or anything else;
  what is committed to disk stays English.
- User-facing strings live in `custom_components/tuya_ipc_p2p/translations/{en,pt-BR}.json`
  only — never hardcoded in Python.

## File organization

- **The root of the integration holds only the modules Home Assistant looks up
  by name** (`__init__.py`, `config_flow.py`, `diagnostics.py`), plus
  `const.py`. Everything else lives in a package named after its concept:

  | Package | Holds |
  |---|---|
  | `api/` | `client.py`, `parsers/` (device of the SDK to model) and `exceptions/` |
  | `coordinators/` | the coordinator that polls the account |
  | `devices/` | the name of each camera in the device registry |
  | `entities/` | the base entity |
  | `flows/` | the options flow and the schema of the account form |
  | `issues/` | the repair issue of a camera that stopped answering, and what watches for it |
  | `models/` | the data types, grouped by subject (`camera/`, `config/`, `diagnostics/`) |
  | `streaming/` | the session of each camera, the loopback server and the encoder |
  | `binary_sensor/`, `camera/` | one entity per file, and `__init__.py` with `PARALLEL_UPDATES` and `async_setup_entry` |

- **One top-level class per file, with no exceptions**: entities, models,
  TypedDicts, enums and exceptions. A platform is a package even with a single
  entity.
- Group by concept, then by kind. Split a package that starts to mix two
  subjects, and do not repeat its name in the files inside it.
- A package re-exports in `__init__.py` what the outside uses.
- A helper function lives in the file of the class that uses it, or in a file
  named after what it does. `type` aliases live next to the model they
  describe; the JSON ones are in `models/json_types.py`.
- **`__init__.py` of the integration package** wires `async_setup_entry`,
  `async_unload_entry`, `async_remove_config_entry_device` and nothing else.

## Models

- A model is a **clean value**: `@dataclass(frozen=True, slots=True)` with
  fields, and at most properties that only read them.
- No conversion inside it (`from_api`, `to_dict`), no I/O and no Home Assistant.
  A parser in `api/parsers/` turns the device of the SDK into the model. A
  missing value is `None`, never 0, `False` or an empty string.
- A secret field uses `field(repr=False)`, so printing the model never shows it.
- `TypedDict` only for what really is JSON: the entry data, the options and the
  diagnostics.

## Entities: one class per entity

- **One class per entity.** Every entity gets its own dedicated class — never
  share a generic class parameterized by an `EntityDescription` subclass with
  callable fields like `value_fn` or `action_fn`. Encode the entity's behaviour
  directly in its class via `@property` and class-level `_attr_*` constants.
  - Don't write an `<DOMAIN><Platform>Description` subclass with a
    `value_fn` / `action_fn` field.
  - Do write `<DOMAIN><Name><Platform>` (e.g.
    `TuyaIpcP2pMotionBinarySensor`).
- The reason: each entity is a discrete contract; mixing them through a
  generic class hides the contract behind indirection and discourages per-entity
  refinement (icons, state attributes, custom logic).
- **Everything that describes an entity is declared in its class**, the icon
  included: `_attr_icon` when it is fixed, an `icon` property when it follows
  the state. Only names and state labels live elsewhere, in `translations/`,
  because each language has its own. There is no `icons.json`: Home Assistant
  needs one only for actions, triggers and conditions.

## Naming

- Public classes are prefixed with `TuyaIpcP2p`.
- Concrete platform entities end with the entity type:
  `TuyaIpcP2pCamera`, `TuyaIpcP2pMotionBinarySensor`.
- Exception classes end with `Error`: `TuyaIpcP2pApiClientError`,
  `…CommunicationError`, `…AuthenticationError`.
- Private attributes / functions are prefixed with `_`.

## Typing

**Strict typing. No generics, no `Any`.** Mypy (`uv run mypy`) enforces this.

Banned: `typing.Any`, `object` as a value type, bare `dict` / `list` / `tuple` /
`set`, `dict[str, Any]`, `Mapping[str, Any]`.

Required:

- Frozen dataclasses for the models and `TypedDict` for persisted JSON (see
  "Models").
- Named `type` aliases for recursive / shared shapes — `JsonPrimitive`,
  `JsonValue`, `JsonObject` in `models/json_types.py`.
- `frozenset[str]` / `tuple[str, ...]` for fixed string collections.
- `cast("TypedDictName", value)` at HA framework boundaries that hand us a
  permissive type (e.g. `entry.data` is `MappingProxyType[str, Any]`).

When narrowing an HA-provided callback signature (e.g. `async_step_user`),
mypy reports `[override]` (Liskov violation). Add `# type: ignore[override]`
with a one-line comment explaining the deliberate narrowing — see
`config_flow.py` for the canonical example.

## Properties and `__init__`

- **A fixed value is an `_attr_*` constant of the class; a value that can change
  is a `@property`.** `translation_key`, `icon`, `device_class`, units and `options` are
  constants. `unique_id`, `device_info`, `available` and the state are
  properties. `binary_sensor/motion_binary_sensor.py` is the example.
- **Never assign `_attr_*` in `__init__` or in a method.** State the entity owns
  itself is a private field read by a property.
- When the body of `__init__` would only call `super().__init__(...)`, omit
  `__init__` entirely and let Python inherit the parent.

## Tasks, connections and processes

- **Only `TuyaIpcP2pCameraSession` starts and stops a stream.** Everything else
  asks it: `async_connect` for a single use, `async_viewing` around anything that
  watches. A viewer that does not go through `async_viewing` is disconnected as
  soon as the idle time ends.
- The start, the stop and the idle release share one lock, and check again inside
  it what they decided outside.
- What acquires something registers its release first, in `async_setup_entry`.
  `async_release_cameras` runs on unload, on a failed setup and when Home
  Assistant stops, and may run more than once.
- A child process runs inside `try`/`finally` from the line after its creation,
  and `async_end_process` is the only way to end one.
- Every wait on a camera, a process or a consumer has a limit, and the limit of an
  outer wait is longer than the inner ones together. Home Assistant waits for
  `async_unload_entry` without a limit of its own (its 10 seconds cover only the
  tasks of `async_on_unload`), so what hangs there also blocks the reload.
- No bare `asyncio.create_task`: an `asyncio.TaskGroup` for helpers that live as
  long as a call, or the task helpers of the config entry.
- Never `suppress(asyncio.CancelledError)` around an `await`: it swallows the
  cancellation of the caller too.

## Imports

- No `from __future__ import annotations`. Python 3.14 evaluates annotations
  only when they are read, so a name imported under `TYPE_CHECKING` needs no
  quotes. Quotes remain in `cast("Name", value)` and in the brackets of a base
  class.
- Relative imports (`from .module import …`, `from ..models import …`) are the
  convention, and `TID252` is ignored for the whole project.
- Move type-only imports into a `TYPE_CHECKING` block (Ruff `TC001`/`TC003`).
- `noqa` comments are reserved for unavoidable framework constraints (e.g.
  `# noqa: ARG001` for HA-framework callback parameters that must exist but go
  unused). Document the reason inline if non-obvious. Never silence to "make
  ruff happy" — fix the underlying code.

## Docstrings

- Every public class, function, method (including `@property`) and `__init__`
  has a docstring. Ruff enforces this via `D102`/`D107`.
- A single sentence is usually enough. Describe the *contract* or the *why*,
  not the obvious implementation.
- Module-level docstring at the top of every `.py` file.
- Avoid restating the type — the signature already does that.

## Comments

- Default to **no comments**. Add one only when the *why* is not obvious from
  the code: a hidden constraint, a workaround, a subtle invariant, or a
  deliberate type-system override.
- Never describe *what* the code does — well-named identifiers handle that.
- **No section dividers** like `# --- API payloads ---` to group related
  declarations. If a file has so many sections that you feel the need for
  visual separators, split it into multiple files instead.

## Logging

- Each module uses the package-level `LOGGER` from `const.py`
  (`LOGGER: Logger = getLogger(__package__)`); never call `logging.getLogger(...)`
  ad-hoc.
- Use **lazy `%`-formatting**, never f-strings — they force string interpolation
  even when the level is filtered:

  ```python
  LOGGER.warning("Refresh failed: %s", exception)   # ✓
  LOGGER.warning(f"Refresh failed: {exception}")    # ✗
  ```

- Levels:
  - `debug` — successful fetch summaries, every-poll diagnostics.
  - `info` — one-shot lifecycle (setup complete, reauth flow started).
  - `warning` — recoverable failures (transient API error, falling back).
  - `error` / `exception` — unrecoverable in current cycle; pair `exception`
    with caught exceptions inside `except` blocks for full tracebacks.
- Never log secrets (`password`, `local_key`, the path of a stream URL) nor what
  identifies a camera (its id, its name): people attach logs to public issues. A
  camera is named by its number, which is its position in the config entry and in
  the diagnostics. Home Assistant itself does log the stream URL when it fails to
  read it: the path is new on every setup and only answers on this machine, and it
  carries no id of the camera.

## Error messages

- Format: `"Failed to <verb> <object>: <cause>"` where `<cause>` is the
  exception or a short reason. Keep them short and grep-able.
- Custom exceptions share a hierarchy: `TuyaIpcP2pApiClientError` (base) →
  `…CommunicationError` (the cloud did not answer) and `…AuthenticationError`
  (it refused the credentials). `TuyaIpcP2pApiClient` wraps the errors of the SDK;
  everything above catches only ours.
- Every error that reaches the user carries a `translation_key`.

## Coordinator and runtime data

- All state flows through `entry.runtime_data: TuyaIpcP2pData`
  (`models/runtime_data.py`), never `hass.data`. It does not exist on an
  unloaded entry: a hook that can run on one checks `entry.state` first.
- The coordinator is typed as
  `DataUpdateCoordinator["Mapping[str, TuyaIpcP2pCameraState]"]`, keyed by device
  id, and `_async_update_data` returns that mapping.
- `await coordinator.async_config_entry_first_refresh()` runs during
  `async_setup_entry`: a failed first refresh raises `ConfigEntryNotReady` and
  Home Assistant retries.
- `always_update=False`: frozen dataclasses compare by value, so listeners run
  only when something changed.
- Error mapping inside `_async_update_data`:
  - Communication errors → serve the last known states while the outage is
    shorter than `FAILURE_GRACE_PERIOD`, then `UpdateFailedUnreachable`, which
    Home Assistant logs as information.
  - Authentication errors → `ConfigEntryAuthFailed`, which starts the reauth
    flow.
  - Any other error of the client → the grace period too, then `UpdateFailed`.

## Config / options / diagnostics

- `config_flow.py` carries `user`, `reauth`, `reauth_confirm` and `reconfigure`
  steps, all sharing one `_async_validate` helper and the schema builder in
  `flows/credentials_schema.py`. The session created to validate an account is
  detached in a `finally`.
- There is no update listener: `TuyaIpcP2pOptionsFlow` extends
  `OptionsFlowWithReload`, and reauth and reconfigure reload through
  `async_update_reload_and_abort`. New options keys go into the
  `TuyaIpcP2pOptionsData` TypedDict in `models/config/options_data.py`.
- `diagnostics.py` returns `TuyaIpcP2pDiagnosticsPayload`. Sensitive
  keys go into the `TO_REDACT: frozenset[str]` constant, identifiers included. The
  entry title is left out, because it is the email of the account, and the cameras
  are a list, because their ids are sensitive too.

## Translations

- Two locales: `en.json` and `pt-BR.json`. `tests/test_translations.py`
  parametrizes over every locale and fails if their nested key sets or their
  placeholders diverge.
- Options strings live under `options.step.init.data`; flow strings under
  `config.step.<step_id>`; selector option labels under
  `selector.<key>.options`; entity names under
  `entity.<platform>.<key>.name`; issue strings under `issues.<issue_id>`;
  errors shown to the user under `exceptions.<key>.message`. Every form field has
  a `data_description`.

## HACS publishing requirements

[Home Assistant Autopilot](https://github.com/marketplace/actions/home-assistant-autopilot)
validates the repository shape on every push: `hassfest`, the catalog checks of
the [Home Assistant Marketplace](https://contributors.home-assistant.io/marketplace/),
`hacs.json` and the versions it declares. The official
[HACS action](https://hacs.xyz/docs/publish/action) and
[hassfest](https://developers.home-assistant.io/blog/2020/04/16/hassfest/) also
run as jobs of their own in `ci.yml`, without `ignore` keys, because the HACS
default catalog asks for their runs when a repository is submitted. Every check
must stay green:

- **One integration per repository**, located in `custom_components/<domain>/`.
- `manifest.json` must declare `domain`, `name`, `version`, `documentation`,
  `issue_tracker`, `codeowners`. The `version` key is **mandatory for custom
  integrations** (omit it in core integrations only) and must parse as
  `AwesomeVersion` — CalVer or SemVer.
- `manifest.json` also declares `integration_type`. JSON carries no comments,
  so the choice is recorded here: this integration declares `hub` because one
  config entry is a Tuya account exposing several cameras, each of which
  becomes its own device. `categories` and `connectivity` are how people find it
  in the Marketplace, and `loggers` names the SDK, so that **Enable debug
  logging** includes it.
- `hacs.json` at the repo root pins the minimum HA core via the
  `homeassistant` key, always the latest release (see `CLAUDE.md`).
- Brand assets live under `custom_components/tuya_ipc_p2p/brand/` —
  `icon.png`, `logo.png` (+ `@2x` variants) and `icon.svg`. They carry Tuya's
  own mark, shared with the author's other Tuya integrations. Home
  Assistant serves the directory directly; nothing is submitted upstream.
- A `README.md` at the repo root is required; HACS surfaces it as the
  integration description. Its header follows the layout below.

[release-autopilot](https://github.com/roquerodrigo/release-autopilot) tags a
release on every merge of the release pull request to `main`; HACS surfaces
the five most recent GitHub releases to users, so keep the changelog grep-able.

## README header

Every repository opens `README.md` with the same header: the title, then the
badges and the "Open your Home Assistant instance" button wrapped in the
Home Assistant Marketplace exclusion markers, so the Marketplace page hides
them and GitHub shows them.

```markdown
# <Title>

<!-- ha-marketplace:exclude-start -->
[![CI](https://github.com/roquerodrigo/<repo>/actions/workflows/ci.yml/badge.svg)](https://github.com/roquerodrigo/<repo>/actions/workflows/ci.yml)
[![GitHub release](https://img.shields.io/github/v/release/roquerodrigo/<repo>)](https://github.com/roquerodrigo/<repo>/releases/latest)
[![Sponsor](https://img.shields.io/badge/Sponsor-%E2%9D%A4-db61a2?logo=githubsponsors&logoColor=white)](https://github.com/sponsors/roquerodrigo)

[![Open your Home Assistant instance and open a repository in the Marketplace.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=roquerodrigo&repository=<repo>&category=integration)
<!-- ha-marketplace:exclude-end -->
```

- `owner=` is always `roquerodrigo`; `repository=` is the repository name.
- `category=integration` for an integration; `category=plugin` for a Lovelace
  card repository.
- The `hacs_repository` redirect opens HACS before Home Assistant 2026.11 and
  the Marketplace from 2026.11 on.
- No `---` separator after the header: the Marketplace hides the badges, so
  the line would open the page.
- Installation, Contributing and License are wrapped in the same markers.
  Headings get no ids in the Marketplace, so visible text never relies on an
  in-page `#anchor` link.

**A private repository gets no "Open your Home Assistant instance" button.**
`my.home-assistant.io` resolves the target through the public GitHub API, so
on a private repository the button lands on something that cannot be
installed. Add it when, and only when, the repository is made public.

## Quality scale

- `quality_scale.yaml` is **optional** and this repository does not ship one.
  It is required only when `manifest.json` declares a `quality_scale` tier —
  and then every claim in it must be honest (`done` only when the rule is
  actually implemented; use `todo`/`exempt` otherwise).
- The goal is to apply the [Bronze/Silver/Gold rules](https://developers.home-assistant.io/docs/core/integration-quality-scale/)
  that are pertinent to the integration; Platinum is an aspiration, not a
  review gate.

## Pre-commit hooks

`pre-commit` is a dev dependency (`pyproject.toml`) and `.pre-commit-config.yaml`
runs ruff format, ruff check and mypy as **local hooks through `uv run`**, so
every commit uses the exact tool versions pinned in `pyproject.toml`/`uv.lock` —
the same ones CI resolves. Never switch these to mirrored hooks
(`ruff-pre-commit`, `mirrors-mypy`): a mirrored hook carries its own version
pin that silently drifts from the project's. Install once per clone:

```bash
pre-commit install
```

The hook runs the same lint gates as CI on every commit. Skip it only on
emergency `git commit --no-verify` and immediately re-run `scripts/lint` (or
the equivalent direct commands).

## Conventional commits

All commits follow [Conventional Commits](https://www.conventionalcommits.org/),
which `release-autopilot` parses to bump the version and write the release
notes and `CHANGELOG.md`:

| Type | Meaning | Bump |
|---|---|---|
| `feat` | New feature | minor |
| `fix` | Bug fix | patch |
| `perf` | Performance improvement | patch |
| `deps` | Dependency bump | patch |
| `docs` | Documentation only | none |
| `refactor` | Refactor without behavior change | none |
| `test` | Test-only change | none |
| `ci` | CI / tooling change | none |
| `chore` | Anything else (rarely) | none |

- Subject line: imperative mood, lowercase, no trailing period.
- Use scopes when useful: `fix(sensor): map non-enum interface values to None`.
- A `BREAKING CHANGE:` footer (or `!` after type) bumps the major version.

## Linting and verification

- Ruff configuration lives in `pyproject.toml` (`[tool.ruff]`) with `select = ["ALL"]`.
- Mypy configuration lives in `pyproject.toml` (`[tool.mypy]`). Run both with
  `uv run ruff check .` and `uv run mypy`.
- After every change run `uv run ruff format --check .`, `uv run ruff check .`,
  `uv run mypy` and `uv run pytest`.
  Both gates mirror CI. `scripts/lint` is a thin wrapper that only chains
  these four commands — running it or running the commands directly is
  equivalent; the wrapper exists so CI, docs and local habits share one
  source of truth.
- Tests live in `tests/`, mirroring the production layout. They fake the network
  edge of the SDK (`tests/tuya_cloud.py`) and nothing above it, so the client and
  the supervised stream are the real ones, and they run a real child process
  (`tests/fake_ffmpeg.py`) and real loopback connections. The 90 % coverage
  gate (`pyproject.toml`, `[tool.pytest.ini_options]`) prevents untested code
  from sneaking in. When a test
  exercises a state that is impossible under the new types, update or remove
  it — never weaken the type to satisfy the test.

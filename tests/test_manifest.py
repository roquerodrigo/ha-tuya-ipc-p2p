import json
import tomllib
from pathlib import Path

import tuya_ipc_p2p_sdk.client

ROOT = Path(__file__).parent.parent
MANIFEST = json.loads(
    (ROOT / "custom_components" / "tuya_ipc_p2p" / "manifest.json").read_text(
        encoding="utf-8"
    )
)


def test_the_suite_runs_on_the_sdk_home_assistant_installs():
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    [requirement] = MANIFEST["requirements"]
    assert requirement.startswith("tuya-ipc-p2p-sdk==")
    assert requirement in pyproject["dependency-groups"]["dev"]


def test_the_debug_log_includes_the_sdk():
    """The switch of the interface only reaches the loggers the manifest names."""
    library = tuya_ipc_p2p_sdk.client.LOGGER.name.partition(".")[0]
    assert library in MANIFEST["loggers"]


def test_what_the_code_uses_of_home_assistant_is_set_up_first():
    assert {"camera", "ffmpeg"} <= set(MANIFEST["dependencies"])

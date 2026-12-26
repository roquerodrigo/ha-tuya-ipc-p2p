import json
import tomllib
from pathlib import Path

import pytest
from homeassistant import components

ROOT = Path(__file__).parent.parent


def test_home_assistant_version_is_the_same_everywhere():
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    minimum = json.loads((ROOT / "hacs.json").read_text(encoding="utf-8"))[
        "homeassistant"
    ]
    development = pyproject["dependency-groups"]["dev"]
    assert f"homeassistant=={minimum}" in development
    assert f"pytest-homeassistant[bluetooth]=={minimum}" in development


@pytest.mark.parametrize("integration", ["camera", "ffmpeg"])
def test_the_libraries_of_core_are_the_ones_home_assistant_pins(integration):
    manifest = Path(components.__path__[0]) / integration / "manifest.json"
    pinned = json.loads(manifest.read_text(encoding="utf-8"))["requirements"]
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    development = {item.lower() for item in pyproject["dependency-groups"]["dev"]}
    assert pinned
    assert {item.lower() for item in pinned} <= development

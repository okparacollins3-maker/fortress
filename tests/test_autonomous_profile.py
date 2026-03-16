from __future__ import annotations

import json
from pathlib import Path

from src.brain.autonomous_profile import AutonomousConfig


ROOT = Path("/Users/dxxb/trap-machine/fortress")


def test_autonomous_config_loads_active_profile() -> None:
    config = AutonomousConfig(ROOT)
    profile = config.get_profile()

    assert profile.name == "Underground_Trap"
    assert profile.buffer_size_active == 2048
    assert profile.clipping_allowed is True
    assert "Abbey Road RS124" in profile.key_plugins


def test_autonomous_config_activate_updates_config_copy(tmp_path: Path) -> None:
    config_path = tmp_path / "autonomous_config.json"
    payload = json.loads((ROOT / "config/autonomous_config.json").read_text(encoding="utf-8"))
    config_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    config = AutonomousConfig(ROOT, config_path=config_path)
    activated = config.activate("High_Class_Basic")
    updated = json.loads(config_path.read_text(encoding="utf-8"))

    assert activated.name == "High_Class_Basic"
    assert updated["active_profile"] == "High_Class_Basic"
    assert updated["profiles"]["High_Class_Basic"]["buffer_size_active"] == 1024

from src.state import StateManager


def test_state_manager_updates() -> None:
    manager = StateManager()
    manager.add_track("808")
    manager.set_tempo(140)
    manager.set_last_command({"intent": "add_instrument"})

    snapshot = manager.snapshot()
    assert snapshot.tracks == ["808"]
    assert snapshot.tempo == 140
    assert snapshot.last_command == {"intent": "add_instrument"}

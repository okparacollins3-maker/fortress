from src.logic import FakeLogicBridge


def test_fake_logic_bridge() -> None:
    bridge = FakeLogicBridge()
    command = {"intent": "add_instrument", "entities": {"instrument": "808"}}
    result = bridge.execute(command)
    assert "Would execute" in result

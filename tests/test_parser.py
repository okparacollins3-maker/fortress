from src.parser import parse_command


def test_add_808() -> None:
    command = parse_command("add 808")
    assert command["intent"] == "add_instrument"
    assert command["entities"]["instrument"] == "808"


def test_add_an_808() -> None:
    command = parse_command("add an 808")
    assert command["intent"] == "add_instrument"
    assert command["entities"]["instrument"] == "808"


def test_modify_sound() -> None:
    command = parse_command("make the 808 darker")
    assert command["intent"] == "modify_sound"
    assert command["entities"]["target"] == "808"
    assert command["entities"]["modification"] == "darker"


def test_create_beat_with_bpm() -> None:
    command = parse_command("create a trap beat at 140 bpm")
    assert command["intent"] == "create_beat"
    assert command["entities"]["style"] == "trap"
    assert command["entities"]["bpm"] == 140


def test_unknown() -> None:
    command = parse_command("this is not a command")
    assert command["intent"] == "unknown"


def test_select_track() -> None:
    command = parse_command("select track 2")
    assert command["intent"] == "select_track"
    assert command["entities"]["track_index"] == 2


def test_rename_track() -> None:
    command = parse_command("rename track 3 to bassline")
    assert command["intent"] == "rename_track"
    assert command["entities"]["track_index"] == 3
    assert command["entities"]["new_name"] == "bassline"


def test_create_midi_pattern() -> None:
    command = parse_command("create trap midi pattern on track 2 at 150 bpm for 4 bars")
    assert command["intent"] == "create_midi_pattern"
    assert command["entities"]["pattern_type"] == "trap"
    assert command["entities"]["style"] == "trap"
    assert command["entities"]["track_index"] == 2
    assert command["entities"]["bpm"] == 150
    assert command["entities"]["bars"] == 4


def test_create_midi_pattern_kick() -> None:
    command = parse_command("create midi pattern kick on track 1 at 140 bpm for 2 bars")
    assert command["intent"] == "create_midi_pattern"
    assert command["entities"]["pattern_type"] == "kick"
    assert command["entities"]["track_index"] == 1
    assert command["entities"]["bpm"] == 140
    assert command["entities"]["bars"] == 2


def test_set_plugin_parameter() -> None:
    command = parse_command(
        "set plugin channel_eq parameter high_cut_hz to 8000 on track 2"
    )
    assert command["intent"] == "set_plugin_parameter"
    assert command["entities"]["plugin_name"] == "channel_eq"
    assert command["entities"]["parameter_name"] == "high_cut_hz"
    assert command["entities"]["value"] == 8000.0
    assert command["entities"]["track_index"] == 2


def test_run_macro() -> None:
    command = parse_command("run macro emergency_stop")
    assert command["intent"] == "run_macro"
    assert command["entities"]["macro_name"] == "emergency_stop"


def test_trigger_plugin_control() -> None:
    command = parse_command("press plugin h-delay control tap on track 1")
    assert command["intent"] == "trigger_plugin_control"
    assert command["entities"]["plugin_name"] == "h-delay"
    assert command["entities"]["parameter_name"] == "tap"
    assert command["entities"]["track_index"] == 1

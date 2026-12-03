import json
from pathlib import Path

ROOT = Path(__file__).parent.parent


def test_code_can_be_imported():
    import features
    import ingest
    import quality_gate
    import train
    import trust_gate

    assert callable(trust_gate.channel_check)
    assert callable(ingest.parse_message)
    assert callable(train.evaluate)
    assert callable(quality_gate.promote)
    assert "area" in features.FEATURES


def test_thresholds_file_has_all_keys():
    thresholds = json.loads((ROOT / "config" / "thresholds.json").read_text())
    for key in ["window_hours", "fail_windows", "pass_windows", "min_trusted", "neighbour_k"]:
        assert key in thresholds


def test_sensor_modes_default_is_real():
    modes = json.loads((ROOT / "config" / "sensor_modes.json").read_text())
    assert modes["default"] == "real"

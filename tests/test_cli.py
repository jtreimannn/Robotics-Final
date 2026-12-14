import pandas as pd

from sva_pid_sim.cli import main

FAILING = """
[motor]
model = "Kraken X60"
count = 2
[mechanism]
type = "elevator"
gearing = 12
[gains]
kP = 1
[scenario]
start = 0.0
goal = 1.0
duration = 0.3
"""


def test_all_presets_pass_check(capsys):
    assert main(["--all", "--check"]) == 0
    assert capsys.readouterr().out.count("[PASS]") == 3


def test_check_fails_when_a_run_does_not_settle(tmp_path, capsys):
    path = tmp_path / "slow.toml"
    path.write_text(FAILING)
    assert main([str(path), "--check"]) == 1
    assert main([str(path)]) == 0  # without --check it just reports
    assert "[FAIL]" in capsys.readouterr().out


def test_bad_preset_exits_2(tmp_path, capsys):
    path = tmp_path / "bad.toml"
    path.write_text(FAILING.replace("kP = 1", "kp = 1"))
    assert main([str(path)]) == 2
    assert "did you mean 'kP'" in capsys.readouterr().err


def test_csv_export(tmp_path):
    out = tmp_path / "run.csv"
    assert main(["arm", "--csv", str(out)]) == 0
    frame = pd.read_csv(out)
    assert {"t", "reference", "actual", "volts", "current", "mode"} <= set(frame.columns)

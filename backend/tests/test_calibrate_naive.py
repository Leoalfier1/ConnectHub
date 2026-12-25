from __future__ import annotations

from pathlib import Path

from eval import calibrate_naive, harness


def test_calibrate_refuses_test_file(tmp_path, capsys):
    test_file = harness.TEST_CSV
    code = calibrate_naive.main(["--file", str(test_file), "--out", str(tmp_path / "out.csv")])
    out = capsys.readouterr().out
    assert code == 2
    assert "Refusing to calibrate" in out

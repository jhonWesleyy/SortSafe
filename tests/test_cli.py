import sys
from pathlib import Path

import pytest

from organizador_arquivos.cli import main


def test_dry_run_summary_counts_simulated_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    source, destination = tmp_path / "source", tmp_path / "destination"
    source.mkdir()
    (source / "a.txt").write_text("a")
    (source / "b.txt").write_text("b")
    argv = ["organizador", "--origem", str(source), "--destino", str(destination), "--dry-run"]
    monkeypatch.setattr(sys, "argv", argv)
    assert main() == 0
    assert "2 arquivos, 2 simulados, 0 falhas." in capsys.readouterr().out

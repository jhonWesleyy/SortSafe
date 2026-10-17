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


def _blank_answer(_prompt: str) -> str:
    return "  "


def test_empty_prompt_answer_is_rejected(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "argv", ["organizador"])
    monkeypatch.setattr("builtins.input", _blank_answer)
    assert main() == 2
    assert "Pasta de origem não informada." in capsys.readouterr().err


def _raise_eof(_prompt: str) -> str:
    raise EOFError


def test_cancelled_prompt_exits_cleanly(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "argv", ["organizador"])
    monkeypatch.setattr("builtins.input", _raise_eof)
    assert main() == 130
    assert "Operação cancelada." in capsys.readouterr().err

import sys
from pathlib import Path

import pytest

from sortsafe import core
from sortsafe.cli import main


def test_dry_run_summary_counts_simulated_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    source, destination = tmp_path / "source", tmp_path / "destination"
    source.mkdir()
    (source / "a.txt").write_text("a")
    (source / "b.txt").write_text("b")
    argv = ["sortsafe", "--origem", str(source), "--destino", str(destination), "--dry-run"]
    monkeypatch.setattr(sys, "argv", argv)
    assert main() == 0
    assert "2 arquivos, 2 simulados, 0 falhas." in capsys.readouterr().out


def _blank_answer(_prompt: str) -> str:
    return "  "


def test_empty_prompt_answer_is_rejected(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "argv", ["sortsafe"])
    monkeypatch.setattr("builtins.input", _blank_answer)
    assert main() == 2
    assert "Pasta de origem não informada." in capsys.readouterr().err


def _raise_eof(_prompt: str) -> str:
    raise EOFError


def test_cancelled_prompt_exits_cleanly(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "argv", ["sortsafe"])
    monkeypatch.setattr("builtins.input", _raise_eof)
    assert main() == 130
    assert "Operação cancelada." in capsys.readouterr().err


def test_progress_bar_is_hidden_when_output_is_not_a_terminal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    source, destination = tmp_path / "source", tmp_path / "destination"
    source.mkdir()
    (source / "a.txt").write_text("a")
    argv = ["sortsafe", "--origem", str(source), "--destino", str(destination)]
    monkeypatch.setattr(sys, "argv", argv)
    assert main() == 0
    assert "[" not in capsys.readouterr().out


def test_validation_error_exits_with_code_2(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    argv = ["sortsafe", "--origem", str(tmp_path / "nada"), "--destino", str(tmp_path / "d")]
    monkeypatch.setattr(sys, "argv", argv)
    assert main() == 2
    assert "Erro: A origem não existe" in capsys.readouterr().err


def test_file_failure_exits_with_code_1(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    source, destination = tmp_path / "source", tmp_path / "destination"
    source.mkdir()
    (source / "bad.txt").write_text("x")

    def fail(_source: Path, _target: Path) -> None:
        raise PermissionError("sem permissão")

    monkeypatch.setattr(core, "move_without_overwrite", fail)
    argv = ["sortsafe", "--origem", str(source), "--destino", str(destination)]
    monkeypatch.setattr(sys, "argv", argv)
    assert main() == 1
    assert "1 arquivos, 0 movidos, 1 falhas." in capsys.readouterr().out


def test_help_explains_each_mode(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "argv", ["sortsafe", "--help"])
    with pytest.raises(SystemExit) as exit_info:
        main()
    assert exit_info.value.code == 0
    out = " ".join(capsys.readouterr().out.split())
    assert "tipo: Categoria/" in out
    assert "data: AAAA/MM/" in out
    assert "hibrido: Categoria/AAAA/MM/ (padrão)" in out

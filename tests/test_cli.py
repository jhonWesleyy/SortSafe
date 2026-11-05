import sys
import tomllib
from pathlib import Path

import pytest

from sortsafe import __version__, fs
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

    monkeypatch.setattr(fs, "move_without_overwrite", fail)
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
    assert "hibrido: Categoria/AAAA/MM/ (padrão, se as regras não definirem outro)" in out
    assert "--regras" in out


def _organize_one(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path]:
    source, destination = tmp_path / "source", tmp_path / "destination"
    source.mkdir()
    (source / "a.txt").write_text("a")
    argv = ["sortsafe", "--origem", str(source), "--destino", str(destination), "--modo", "tipo"]
    monkeypatch.setattr(sys, "argv", argv)
    assert main() == 0
    return source, destination


def _undo_argv(monkeypatch: pytest.MonkeyPatch, *args: str) -> None:
    monkeypatch.setattr(sys, "argv", ["sortsafe", "desfazer", *args])


def test_cli_undo_returns_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    source, destination = _organize_one(tmp_path, monkeypatch)
    capsys.readouterr()
    _undo_argv(monkeypatch, "--destino", str(destination))
    assert main() == 0
    out = capsys.readouterr().out
    assert "Desfeito: 1 arquivos devolvidos, 0 não encontrados, 0 falhas." in out
    assert f"Origem: {source.resolve()}" in out
    assert f"Log: {destination.resolve() / 'sortsafe.log'}" in out
    assert (source / "a.txt").exists()


def test_cli_undo_twice_with_single_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _, destination = _organize_one(tmp_path, monkeypatch)
    _undo_argv(monkeypatch, "--destino", str(destination))
    assert main() == 0
    capsys.readouterr()
    assert main() == 2
    assert "Nada para desfazer em" in capsys.readouterr().err


def test_cli_undo_reports_missing_with_code_1(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _, destination = _organize_one(tmp_path, monkeypatch)
    (destination / "Documentos" / "a.txt").unlink()
    capsys.readouterr()
    _undo_argv(monkeypatch, "--destino", str(destination))
    assert main() == 1
    out = capsys.readouterr().out
    assert "Desfeito: 0 arquivos devolvidos, 1 não encontrados, 0 falhas." in out
    assert "Não encontrado: " in out


def test_cli_undo_accepts_relative_destination(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source, _ = _organize_one(tmp_path, monkeypatch)
    monkeypatch.chdir(tmp_path)
    _undo_argv(monkeypatch, "--destino", "destination/")
    assert main() == 0
    assert (source / "a.txt").exists()


def test_cli_undo_dry_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _, destination = _organize_one(tmp_path, monkeypatch)
    capsys.readouterr()
    _undo_argv(monkeypatch, "--destino", str(destination), "--dry-run")
    assert main() == 0
    assert "Simulação: 1 arquivos seriam devolvidos, 0 não encontrados." in capsys.readouterr().out
    assert (destination / "Documentos" / "a.txt").exists()


def test_cli_undo_asks_for_destination(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _undo_argv(monkeypatch)
    monkeypatch.setattr("builtins.input", _raise_eof)
    assert main() == 130
    assert "Operação cancelada." in capsys.readouterr().err


def test_cli_help_mentions_undo(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "argv", ["sortsafe", "--help"])
    with pytest.raises(SystemExit) as exit_info:
        main()
    assert exit_info.value.code == 0
    assert "sortsafe desfazer --destino PASTA" in " ".join(capsys.readouterr().out.split())


def test_cli_undo_help(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    _undo_argv(monkeypatch, "--help")
    with pytest.raises(SystemExit) as exit_info:
        main()
    assert exit_info.value.code == 0
    assert "usage: sortsafe desfazer" in capsys.readouterr().out


def _fail_mark(*_args: object, **_kwargs: object) -> None:
    raise OSError(28, "No space left on device")


def test_cli_undo_warns_when_mark_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _, destination = _organize_one(tmp_path, monkeypatch)
    capsys.readouterr()
    monkeypatch.setattr("sortsafe.undo.mark_undone", _fail_mark)
    _undo_argv(monkeypatch, "--destino", str(destination))
    assert main() == 1
    captured = capsys.readouterr()
    assert "Desfeito: 1 arquivos devolvidos, 0 não encontrados, 0 falhas." in captured.out
    assert "Aviso: não foi possível marcar a execução como desfeita" in captured.err


def _rules_argv(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, rules: str | None) -> Path:
    source, destination = tmp_path / "source", tmp_path / "destination"
    source.mkdir()
    (source / "fatura.pdf").write_text("f")
    argv = ["sortsafe", "--origem", str(source), "--destino", str(destination), "--modo", "tipo"]
    if rules is not None:
        path = tmp_path / "regras.toml"
        path.write_text(rules)
        argv += ["--regras", str(path)]
    monkeypatch.setattr(sys, "argv", argv)
    return destination


def test_cli_rules_option_and_summary_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    rules = 'versao = 1\n[[regras]]\npasta = "Faturas"\nnome = "*fatura*"\n'
    destination = _rules_argv(tmp_path, monkeypatch, rules)
    assert main() == 0
    out = capsys.readouterr().out
    rules_line = f"Regras: {(tmp_path / 'regras.toml').resolve()}"
    assert rules_line in out
    assert out.index(rules_line) < out.index("Log:")
    assert (destination / "Faturas" / "fatura.pdf").exists()


def test_cli_invalid_rules_exit_2(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _rules_argv(tmp_path, monkeypatch, "versao = 2\n")
    assert main() == 2
    assert capsys.readouterr().err.startswith("Erro: Regras inválidas em")


def test_cli_without_rules_has_no_rules_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _rules_argv(tmp_path, monkeypatch, None)
    assert main() == 0
    assert "Regras:" not in capsys.readouterr().out


def test_progress_bar_is_shown_on_terminal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    source, destination = tmp_path / "source", tmp_path / "destination"
    source.mkdir()
    (source / "a.txt").write_text("a")
    argv = ["sortsafe", "--origem", str(source), "--destino", str(destination)]
    monkeypatch.setattr(sys, "argv", argv)
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True)
    assert main() == 0
    assert "[" + "#" * 30 + "] 1/1" in capsys.readouterr().out


def test_undo_progress_bar_is_shown_on_terminal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _, destination = _organize_one(tmp_path, monkeypatch)
    capsys.readouterr()
    _undo_argv(monkeypatch, "--destino", str(destination))
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True)
    assert main() == 0
    assert "[" + "#" * 30 + "] 1/1" in capsys.readouterr().out


def test_version_is_consistent(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    pyproject = Path(__file__).resolve().parent.parent / "pyproject.toml"
    declared = tomllib.loads(pyproject.read_text(encoding="utf-8"))["project"]["version"]
    assert declared == __version__ == "0.2.0"
    monkeypatch.setattr(sys, "argv", ["sortsafe", "--version"])
    with pytest.raises(SystemExit):
        main()
    assert capsys.readouterr().out.strip() == "sortsafe 0.2.0"


@pytest.mark.parametrize("dry_run", [False, True], ids=["real", "dry-run"])
def test_file_already_in_place_exits_with_code_0(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    dry_run: bool,
) -> None:
    destination = tmp_path / "D"
    source = destination / "Imagens"
    source.mkdir(parents=True)
    (source / "foto.jpg").write_text("foto")
    argv = ["sortsafe", "--origem", str(source), "--destino", str(destination), "--modo", "tipo"]
    monkeypatch.setattr(sys, "argv", [*argv, "--dry-run"] if dry_run else argv)
    assert main() == 0
    out = capsys.readouterr().out
    assert "1 arquivos, 0 " in out
    assert "1 já organizados, 0 falhas." in out
    assert (source / "foto.jpg").exists()
    assert not (source / "foto (1).jpg").exists()


def test_summary_omits_already_in_place_when_zero(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    source, destination = tmp_path / "source", tmp_path / "destination"
    source.mkdir()
    (source / "a.txt").write_text("a")
    argv = ["sortsafe", "--origem", str(source), "--destino", str(destination)]
    monkeypatch.setattr(sys, "argv", argv)
    assert main() == 0
    assert "já organizados" not in capsys.readouterr().out


def test_main_accepts_argv_without_touching_sys_argv(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "argv", ["sortsafe", "--modo", "invalido"])
    source, destination = tmp_path / "source", tmp_path / "destination"
    source.mkdir()
    (source / "a.txt").write_text("a")
    assert main(["--origem", str(source), "--destino", str(destination)]) == 0
    assert (destination / "Documentos").is_dir()
    assert main(["desfazer", "--destino", str(destination)]) == 0
    assert (source / "a.txt").read_text() == "a"
    assert "Desfeito: 1 arquivos devolvidos" in capsys.readouterr().out

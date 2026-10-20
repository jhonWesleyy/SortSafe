import errno
import os
from pathlib import Path

import pytest

from sortsafe import rules_file
from sortsafe.domain.categories import Mode
from sortsafe.domain.errors import OrganizerError
from sortsafe.rules_file import MAX_RULES_SIZE, find_rules, load_rules


def test_find_rules_uses_destination_file(tmp_path: Path) -> None:
    (tmp_path / "sortsafe.toml").write_text("versao = 1\n")
    rules = find_rules(tmp_path, None)
    assert rules is not None
    assert rules.path == tmp_path / "sortsafe.toml"


def test_find_rules_without_file_returns_none(tmp_path: Path) -> None:
    assert find_rules(tmp_path, None) is None


def test_explicit_rules_win_over_destination(tmp_path: Path) -> None:
    (tmp_path / "sortsafe.toml").write_text('versao = 1\nmodo = "data"\n')
    explicit = tmp_path / "outras.toml"
    explicit.write_text('versao = 1\nmodo = "tipo"\n')
    rules = find_rules(tmp_path, explicit)
    assert rules is not None
    assert rules.mode is Mode.TYPE


def test_missing_explicit_rules_are_rejected(tmp_path: Path) -> None:
    with pytest.raises(OrganizerError, match="Arquivo de regras não encontrado:"):
        find_rules(tmp_path, tmp_path / "nao-existe.toml")


def test_destination_rules_symlink_is_rejected(tmp_path: Path) -> None:
    real = tmp_path / "real.toml"
    real.write_text("versao = 1\n")
    destination = tmp_path / "destination"
    destination.mkdir()
    link = destination / "sortsafe.toml"
    link.symlink_to(real)
    with pytest.raises(OrganizerError, match="link simbólico"):
        find_rules(destination, None)
    assert find_rules(destination, link) is not None


def test_rules_directory_is_rejected(tmp_path: Path) -> None:
    (tmp_path / "sortsafe.toml").mkdir()
    with pytest.raises(OrganizerError, match="não é um arquivo comum"):
        find_rules(tmp_path, None)


def test_rules_fifo_is_rejected(tmp_path: Path) -> None:
    os.mkfifo(tmp_path / "sortsafe.toml")
    with pytest.raises(OrganizerError, match="não é um arquivo comum"):
        find_rules(tmp_path, None)


def test_large_rules_file_is_rejected(tmp_path: Path) -> None:
    (tmp_path / "sortsafe.toml").write_bytes(b"#" * (MAX_RULES_SIZE + 1))
    with pytest.raises(OrganizerError, match="maior que 1 MiB"):
        find_rules(tmp_path, None)


@pytest.mark.parametrize("content", [b"\xff", b"versao = "])
def test_unreadable_rules_are_rejected(tmp_path: Path, content: bytes) -> None:
    path = tmp_path / "regras.toml"
    path.write_bytes(content)
    with pytest.raises(OrganizerError) as error:
        load_rules(path, follow_symlinks=True)
    assert str(error.value).startswith(f"Regras inválidas em {path}: ")


def test_examples_are_valid() -> None:
    examples = sorted((Path(__file__).parent.parent / "docs" / "exemplos").glob("*.toml"))
    assert {path.name for path in examples} == {"para.toml", "johnny-decimal.toml"}
    for path in examples:
        assert load_rules(path, follow_symlinks=False).rules


def test_deeply_nested_toml_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "regras.toml"
    path.write_text("x = " + "[" * 100_000)
    with pytest.raises(OrganizerError) as error:
        load_rules(path, follow_symlinks=True)
    assert str(error.value).startswith(f"Regras inválidas em {path}: ")


@pytest.mark.skipif(os.geteuid() == 0, reason="root lê arquivos mesmo sem permissão")
def test_unreadable_rules_permission_is_explained(tmp_path: Path) -> None:
    path = tmp_path / "regras.toml"
    path.write_text("versao = 1\n")
    path.chmod(0o000)
    try:
        with pytest.raises(OrganizerError) as error:
            load_rules(path, follow_symlinks=True)
    finally:
        path.chmod(0o600)
    assert str(error.value).startswith(f"Não foi possível ler o arquivo de regras {path}: ")


def test_read_error_after_open_is_explained(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "regras.toml"
    path.write_text("versao = 1\n")

    def failing_fstat(fd: int) -> os.stat_result:
        raise OSError(errno.EIO, "Input/output error")

    monkeypatch.setattr(rules_file.os, "fstat", failing_fstat)
    with pytest.raises(OrganizerError) as error:
        load_rules(path, follow_symlinks=True)
    expected = f"Não foi possível ler o arquivo de regras {path}: Input/output error"
    assert str(error.value) == expected


def test_explicit_rules_symlink_loop_is_not_called_a_symlink(tmp_path: Path) -> None:
    # Com --regras os links são seguidos; ELOOP aí significa ciclo, não "é um link".
    first, second = tmp_path / "a.toml", tmp_path / "b.toml"
    first.symlink_to(second)
    second.symlink_to(first)
    with pytest.raises(OrganizerError) as error:
        find_rules(tmp_path, first)
    assert str(error.value).startswith("Não foi possível ler o arquivo de regras ")


@pytest.mark.skipif(os.geteuid() == 0, reason="root lê pastas mesmo sem permissão")
def test_unsearchable_destination_rules_are_not_silently_skipped(tmp_path: Path) -> None:
    destination = tmp_path / "destination"
    destination.mkdir()
    (destination / "sortsafe.toml").write_text("versao = 1\n")
    destination.chmod(0o000)
    try:
        with pytest.raises(OrganizerError) as error:
            find_rules(destination, None)
    finally:
        destination.chmod(0o700)
    assert str(error.value).startswith(
        f"Não foi possível ler o arquivo de regras {destination / 'sortsafe.toml'}: "
    )


def test_destination_under_a_file_has_no_rules(tmp_path: Path) -> None:
    # O erro real (o pai do destino é um arquivo) aparece depois, ao criar o destino.
    (tmp_path / "arquivo").write_text("x")
    assert find_rules(tmp_path / "arquivo" / "dest", None) is None


def test_read_error_without_strerror_is_still_explained(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "regras.toml"
    path.write_text("versao = 1\n")

    def failing_fstat(fd: int) -> os.stat_result:
        raise OSError("falha sem código")

    monkeypatch.setattr(rules_file.os, "fstat", failing_fstat)
    with pytest.raises(OrganizerError) as error:
        load_rules(path, follow_symlinks=True)
    assert str(error.value) == f"Não foi possível ler o arquivo de regras {path}: falha sem código"

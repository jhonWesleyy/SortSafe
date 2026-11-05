import errno
import logging
import os
import re
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from sortsafe import fs
from sortsafe.domain.categories import Mode
from sortsafe.domain.errors import OrganizerError
from sortsafe.fs import collision_safe_path, make_real_dirs, move_without_overwrite
from sortsafe.organize import OrganizerOptions, RunSummary, organize, validate_paths


def _set_mtime(path: Path, year: int, month: int) -> None:
    timestamp = datetime(year, month, 15).timestamp()
    path.touch()
    os.utime(path, (timestamp, timestamp))


@pytest.mark.parametrize(
    ("mode", "expected"),
    [
        (Mode.TYPE, Path("Imagens") / "foto.png"),
        (Mode.DATE, Path("2024") / "03" / "foto.png"),
        (Mode.HYBRID, Path("Imagens") / "2024" / "03" / "foto.png"),
    ],
)
def test_organizes_by_mode(tmp_path: Path, mode: Mode, expected: Path) -> None:
    source, destination = tmp_path / "source", tmp_path / "destination"
    source.mkdir()
    file = source / "foto.png"
    _set_mtime(file, 2024, 3)
    result = organize(OrganizerOptions(source, destination, mode))
    assert (destination / expected).exists()
    assert result.moved == result.total == 1
    assert (destination / "sortsafe.log").exists()


def test_dry_run_keeps_source_files(tmp_path: Path) -> None:
    source, destination = tmp_path / "source", tmp_path / "destination"
    source.mkdir()
    file = source / "notes.txt"
    file.write_text("hello")
    result = organize(OrganizerOptions(source, destination, Mode.TYPE, True))
    assert file.exists()
    assert result.skipped == 1
    assert result.moved == 0


def test_collision_gets_safe_suffix(tmp_path: Path) -> None:
    source, destination = tmp_path / "source", tmp_path / "destination"
    source.mkdir()
    existing = destination / "Documentos" / "report.txt"
    existing.parent.mkdir(parents=True)
    existing.write_text("old")
    (source / "report.txt").write_text("new")
    organize(OrganizerOptions(source, destination, Mode.TYPE))
    assert existing.read_text() == "old"
    assert (existing.parent / "report (1).txt").read_text() == "new"


def test_rejects_destination_inside_source(tmp_path: Path) -> None:
    source = tmp_path / "source"
    source.mkdir()
    with pytest.raises(OrganizerError, match="dentro"):
        validate_paths(source, source / "nested")


def test_hidden_files_are_ignored(tmp_path: Path) -> None:
    source, destination = tmp_path / "source", tmp_path / "destination"
    source.mkdir()
    (source / ".DS_Store").write_text("x")
    (source / "notes.txt").write_text("hello")
    result = organize(OrganizerOptions(source, destination, Mode.TYPE))
    assert result.total == result.moved == 1
    assert (source / ".DS_Store").exists()
    assert not (destination / "Outros").exists()


def test_symlink_is_moved_as_link(tmp_path: Path) -> None:
    source, destination = tmp_path / "source", tmp_path / "destination"
    source.mkdir()
    real = tmp_path / "real.txt"
    real.write_text("data")
    (source / "link.txt").symlink_to(real)
    organize(OrganizerOptions(source, destination, Mode.TYPE))
    moved = destination / "Documentos" / "link.txt"
    assert moved.is_symlink()
    assert moved.resolve() == real.resolve()


def test_move_refuses_existing_target(tmp_path: Path) -> None:
    src, dst = tmp_path / "new.txt", tmp_path / "old.txt"
    src.write_text("new")
    dst.write_text("old")
    with pytest.raises(FileExistsError):
        move_without_overwrite(src, dst)
    assert src.read_text() == "new"
    assert dst.read_text() == "old"


def _fail_link(*_args: object, **_kwargs: object) -> None:
    raise OSError(errno.EXDEV, "Cross-device link")


def test_move_copies_when_hard_link_fails(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(os, "link", _fail_link)
    src, dst = tmp_path / "new.txt", tmp_path / "moved.txt"
    src.write_text("new")
    _set_mtime(src, 2023, 7)
    src.chmod(0o640)
    move_without_overwrite(src, dst)
    assert not src.exists()
    assert dst.read_text() == "new"
    assert datetime.fromtimestamp(dst.stat().st_mtime).date() == datetime(2023, 7, 15).date()
    assert dst.stat().st_mode & 0o777 == 0o640


def test_move_copy_fallback_refuses_existing_target(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(os, "link", _fail_link)
    src, dst = tmp_path / "new.txt", tmp_path / "old.txt"
    src.write_text("new")
    dst.write_text("old")
    with pytest.raises(FileExistsError):
        move_without_overwrite(src, dst)
    assert src.read_text() == "new"
    assert dst.read_text() == "old"


def _fail_unlink_of(monkeypatch: pytest.MonkeyPatch, *paths: Path) -> None:
    """Faz `Path.unlink` falhar para os caminhos dados, sem chmod (que não impede o root)."""
    original = Path.unlink
    refused = {p.resolve() for p in paths}

    def fake(self: Path, missing_ok: bool = False) -> None:
        if self.resolve() in refused:
            raise PermissionError(errno.EACCES, "Permission denied", str(self))
        original(self, missing_ok)

    monkeypatch.setattr(Path, "unlink", fake)


@pytest.mark.parametrize("hard_link", [True, False], ids=["hard-link", "copia"])
def test_target_is_removed_when_source_cannot_be_removed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, hard_link: bool
) -> None:
    source, destination = tmp_path / "source", tmp_path / "destination"
    source.mkdir()
    (source / "a.pdf").write_text("conteúdo")
    if not hard_link:
        monkeypatch.setattr(os, "link", _fail_link)
    _fail_unlink_of(monkeypatch, source / "a.pdf")
    result = organize(OrganizerOptions(source, destination, Mode.TYPE))
    assert (source / "a.pdf").read_text() == "conteúdo"
    assert list((destination / "Documentos").iterdir()) == []
    assert (result.total, result.moved, result.failed) == (1, 0, 1)
    assert not list((destination / ".sortsafe" / "execucoes").glob("*.jsonl"))


def test_original_error_is_raised_when_target_cannot_be_removed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    src, dst = tmp_path / "a.pdf", tmp_path / "b.pdf"
    src.write_text("conteúdo")
    _fail_unlink_of(monkeypatch, src, dst)
    with pytest.raises(PermissionError) as error:
        move_without_overwrite(src, dst)
    assert error.value.filename == str(src)
    assert src.read_text() == "conteúdo"


def test_dry_run_predicts_collisions_within_batch(tmp_path: Path) -> None:
    source, destination = tmp_path / "source", tmp_path / "destination"
    source.mkdir()
    existing = destination / "Documentos" / "report.txt"
    existing.parent.mkdir(parents=True)
    existing.write_text("old")
    (source / "report.txt").write_text("new")
    (source / "report (1).txt").write_text("other")
    organize(OrganizerOptions(source, destination, Mode.TYPE, True))
    log = (destination / "sortsafe.log").read_text(encoding="utf-8")
    assert f"{source / 'report (1).txt'} -> {existing.parent / 'report (1).txt'}" in log
    assert f"{source / 'report.txt'} -> {existing.parent / 'report (2).txt'}" in log


def _source_with(tmp_path: Path, *names: str) -> tuple[Path, Path]:
    source, destination = tmp_path / "source", tmp_path / "destination"
    source.mkdir()
    for name in names:
        (source / name).write_text(name)
    return source, destination


def _fail_on_bad(monkeypatch: pytest.MonkeyPatch) -> None:
    original = fs.move_without_overwrite

    def fake(source: Path, target: Path) -> None:
        if source.name == "bad.txt":
            raise PermissionError("sem permissão")
        original(source, target)

    monkeypatch.setattr(fs, "move_without_overwrite", fake)


def test_file_failure_is_counted_without_stopping_batch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source, destination = _source_with(tmp_path, "a.txt", "bad.txt", "c.txt")
    _fail_on_bad(monkeypatch)
    result = organize(OrganizerOptions(source, destination, Mode.TYPE))
    assert (result.total, result.moved, result.failed) == (3, 2, 1)
    assert (source / "bad.txt").exists()
    assert "Falha ao processar" in (destination / "sortsafe.log").read_text(encoding="utf-8")


@pytest.mark.parametrize(
    ("name", "category"),
    [("data.xyz", "Outros"), ("semextensao", "Outros"), ("FOTO.PNG", "Imagens")],
)
def test_category_by_extension(tmp_path: Path, name: str, category: str) -> None:
    source, destination = _source_with(tmp_path, name)
    organize(OrganizerOptions(source, destination, Mode.TYPE))
    assert (destination / category / name).exists()


def test_subfolders_are_left_untouched(tmp_path: Path) -> None:
    source, destination = _source_with(tmp_path, "a.txt")
    nested = source / "sub" / "inner.txt"
    nested.parent.mkdir()
    nested.write_text("x")
    result = organize(OrganizerOptions(source, destination, Mode.TYPE))
    assert result.total == 1
    assert nested.exists()


def test_empty_source(tmp_path: Path) -> None:
    source, destination = _source_with(tmp_path)
    result = organize(OrganizerOptions(source, destination, Mode.HYBRID))
    assert result == RunSummary(total=0, moved=0, skipped=0, failed=0)
    assert (destination / "sortsafe.log").exists()


def test_dry_run_creates_no_category_folders(tmp_path: Path) -> None:
    source, destination = _source_with(tmp_path, "a.txt", "b.png")
    organize(OrganizerOptions(source, destination, Mode.HYBRID, True))
    assert [p.name for p in destination.iterdir()] == ["sortsafe.log"]


def test_rejects_missing_source(tmp_path: Path) -> None:
    with pytest.raises(OrganizerError, match="não existe"):
        validate_paths(tmp_path / "nada", tmp_path / "destination")


def test_rejects_source_that_is_a_file(tmp_path: Path) -> None:
    file = tmp_path / "file.txt"
    file.write_text("x")
    with pytest.raises(OrganizerError, match="não é uma pasta"):
        validate_paths(file, tmp_path / "destination")


def test_rejects_same_source_and_destination(tmp_path: Path) -> None:
    with pytest.raises(OrganizerError, match="mesma pasta"):
        validate_paths(tmp_path, tmp_path)


def test_rejects_destination_that_is_a_file(tmp_path: Path) -> None:
    source = tmp_path / "source"
    source.mkdir()
    file = tmp_path / "file.txt"
    file.write_text("x")
    with pytest.raises(OrganizerError, match="existe, mas não é uma pasta"):
        validate_paths(source, file)


def test_refuses_log_that_is_a_symlink(tmp_path: Path) -> None:
    source, destination = _source_with(tmp_path, "a.txt")
    destination.mkdir()
    victim = tmp_path / "victim.txt"
    victim.write_text("original")
    (destination / "sortsafe.log").symlink_to(victim)
    with pytest.raises(OrganizerError, match="link simbólico"):
        organize(OrganizerOptions(source, destination, Mode.TYPE))
    assert victim.read_text() == "original"
    assert (source / "a.txt").exists()


def test_log_escapes_control_characters_in_names(tmp_path: Path) -> None:
    source, destination = _source_with(tmp_path, "x\nINJETADO.txt")
    organize(OrganizerOptions(source, destination, Mode.TYPE))
    log = (destination / "sortsafe.log").read_text(encoding="utf-8")
    assert not any(line.startswith("INJETADO") for line in log.splitlines())
    assert "x\\nINJETADO.txt" in log


def test_refuses_category_folder_that_is_a_symlink(tmp_path: Path) -> None:
    source, destination = _source_with(tmp_path, "a.txt")
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    destination.mkdir()
    (destination / "Documentos").symlink_to(elsewhere, target_is_directory=True)
    result = organize(OrganizerOptions(source, destination, Mode.TYPE))
    assert (result.moved, result.failed) == (0, 1)
    assert list(elsewhere.iterdir()) == []
    assert (source / "a.txt").exists()


def test_copy_fallback_does_not_change_stat_through_swapped_symlink(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(os, "link", _fail_link)
    src, dst = tmp_path / "new.txt", tmp_path / "moved.txt"
    src.write_text("new")
    src.chmod(0o600)
    victim = tmp_path / "victim.txt"
    victim.write_text("v")
    victim.chmod(0o644)
    original_copy = fs.shutil.copyfileobj

    def copy_then_swap(fsrc: Any, fdst: Any) -> None:
        original_copy(fsrc, fdst)
        dst.unlink()
        dst.symlink_to(victim)

    monkeypatch.setattr(fs.shutil, "copyfileobj", copy_then_swap)
    move_without_overwrite(src, dst)
    assert victim.stat().st_mode & 0o777 == 0o644


def test_make_real_dirs_returns_only_created_folders(tmp_path: Path) -> None:
    (tmp_path / "Imagens").mkdir()
    created = make_real_dirs(tmp_path, tmp_path / "Imagens" / "2024" / "03")
    assert created == [tmp_path / "Imagens" / "2024", tmp_path / "Imagens" / "2024" / "03"]
    assert make_real_dirs(tmp_path, tmp_path / "Imagens" / "2024" / "03") == []


def test_collision_safe_path_avoids_dangling_symlink(tmp_path: Path) -> None:
    (tmp_path / "a.txt").symlink_to(tmp_path / "sumiu")
    assert collision_safe_path(tmp_path / "a.txt", set()) == tmp_path / "a (1).txt"


INVOICE_RULES = 'versao = 1\n[[regras]]\npasta = "Finanças/Faturas"\nnome = "*fatura*"\n'


def test_rules_choose_folder_in_type_and_hybrid_modes(tmp_path: Path) -> None:
    source, typed = _source_with(tmp_path, "fatura.pdf")
    typed.mkdir()
    (typed / "sortsafe.toml").write_text(INVOICE_RULES)
    summary = organize(OrganizerOptions(source, typed, Mode.TYPE))
    assert (typed / "Finanças" / "Faturas" / "fatura.pdf").exists()
    assert summary.rules == typed.resolve() / "sortsafe.toml"

    hybrid = tmp_path / "hybrid"
    hybrid.mkdir()
    (hybrid / "sortsafe.toml").write_text(INVOICE_RULES)
    _set_mtime(source / "fatura (2).pdf", 2024, 3)
    organize(OrganizerOptions(source, hybrid, Mode.HYBRID))
    assert (hybrid / "Finanças" / "Faturas" / "2024" / "03" / "fatura (2).pdf").exists()


def test_mode_precedence(tmp_path: Path) -> None:
    source, destination = _source_with(tmp_path, "a.txt")
    _set_mtime(source / "a.txt", 2024, 3)
    destination.mkdir()
    (destination / "sortsafe.toml").write_text('versao = 1\nmodo = "tipo"\n')
    organize(OrganizerOptions(source, destination, None))
    assert (destination / "Documentos" / "a.txt").exists()

    _set_mtime(source / "b.txt", 2024, 3)
    organize(OrganizerOptions(source, destination, Mode.HYBRID))
    assert (destination / "Documentos" / "2024" / "03" / "b.txt").exists()

    _set_mtime(source / "c.txt", 2024, 3)
    other = tmp_path / "other"
    organize(OrganizerOptions(source, other, None))
    assert (other / "Documentos" / "2024" / "03" / "c.txt").exists()


def test_explicit_rules_with_date_mode_are_rejected(tmp_path: Path) -> None:
    source, destination = _source_with(tmp_path, "a.txt")
    rules = tmp_path / "regras.toml"
    rules.write_text(INVOICE_RULES)
    options = OrganizerOptions(source, destination, Mode.DATE, rules_path=rules)
    with pytest.raises(OrganizerError, match="As regras não se aplicam ao modo data."):
        organize(options)
    assert (source / "a.txt").exists()


def test_destination_rules_are_ignored_in_date_mode(tmp_path: Path) -> None:
    source, destination = _source_with(tmp_path, "fatura.pdf")
    _set_mtime(source / "fatura.pdf", 2024, 3)
    destination.mkdir()
    (destination / "sortsafe.toml").write_text(INVOICE_RULES)
    summary = organize(OrganizerOptions(source, destination, Mode.DATE))
    assert (destination / "2024" / "03" / "fatura.pdf").exists()
    assert summary.rules is None
    log = (destination / "sortsafe.log").read_text(encoding="utf-8")
    assert "Regras de" in log and "ignoradas no modo data" in log


def test_invalid_rules_leave_destination_untouched(tmp_path: Path) -> None:
    source, destination = _source_with(tmp_path, "a.txt")
    rules = tmp_path / "regras.toml"
    rules.write_text("versao = 2\n")
    options = OrganizerOptions(source, destination, Mode.TYPE, True, rules_path=rules)
    with pytest.raises(OrganizerError, match="Regras inválidas"):
        organize(options)
    assert not destination.exists()


def test_log_records_rules(tmp_path: Path) -> None:
    source, destination = _source_with(tmp_path, "a.txt")
    rules = tmp_path / "regras.toml"
    rules.write_text(INVOICE_RULES)
    options = OrganizerOptions(source, destination, Mode.TYPE, True, rules_path=rules)
    organize(options)
    organize(OrganizerOptions(source, tmp_path / "plain", Mode.TYPE, True))
    assert f"regras={rules.resolve()}" in (destination / "sortsafe.log").read_text("utf-8")
    assert "regras=nenhuma" in (tmp_path / "plain" / "sortsafe.log").read_text("utf-8")


def test_rules_file_inside_source_is_not_moved(tmp_path: Path) -> None:
    source, destination = _source_with(tmp_path, "fatura.pdf")
    rules = source / "sortsafe.toml"
    rules.write_text(INVOICE_RULES)
    options = OrganizerOptions(source, destination, Mode.TYPE, rules_path=rules)
    summary = organize(options)
    assert rules.exists()
    assert (summary.total, summary.moved) == (1, 1)
    assert (destination / "Finanças" / "Faturas" / "fatura.pdf").exists()


def test_log_lines_unchanged(tmp_path: Path) -> None:
    source, destination = tmp_path / "source", tmp_path / "destination"
    source.mkdir()
    (source / "a.txt").write_text("a")
    (source / "b.png").write_text("b")
    organize(OrganizerOptions(source, destination, Mode.TYPE))
    src, dst = source.resolve(), destination.resolve()
    lines = [
        re.sub(r"^\S+ \S+ ", "", line)
        for line in (destination / "sortsafe.log").read_text(encoding="utf-8").splitlines()
    ]
    assert lines == [
        f"INFO Início: origem={src} destino={dst} modo=tipo dry_run=False regras=nenhuma",
        f"INFO Movido {src}/a.txt -> {dst}/Documentos/a.txt",
        f"INFO Movido {src}/b.png -> {dst}/Imagens/b.png",
        "INFO Fim: total=2 movidos=2 simulados=0 falhas=0",
    ]


def test_organize_reports_progress(tmp_path: Path) -> None:
    source, destination = tmp_path / "source", tmp_path / "destination"
    source.mkdir()
    (source / "a.txt").write_text("a")
    (source / "b.txt").write_text("b")
    calls: list[tuple[int, int]] = []
    organize(
        OrganizerOptions(source, destination, Mode.TYPE),
        on_progress=lambda current, total: calls.append((current, total)),
    )
    assert calls == [(1, 2), (2, 2)]


def test_symlink_in_source_uses_target_mtime(tmp_path: Path) -> None:
    source, destination = tmp_path / "source", tmp_path / "destination"
    source.mkdir()
    real = tmp_path / "real.txt"
    _set_mtime(real, 2020, 5)
    (source / "link.txt").symlink_to(real)
    organize(OrganizerOptions(source, destination, Mode.HYBRID))
    moved = destination / "Documentos" / "2020" / "05" / "link.txt"
    assert moved.is_symlink()
    assert moved.resolve() == real.resolve()


def test_destination_rules_choosing_date_mode_are_rejected(tmp_path: Path) -> None:
    source, destination = _source_with(tmp_path, "a.txt")
    destination.mkdir()
    (destination / "sortsafe.toml").write_text('versao = 1\nmodo = "data"\n')
    with pytest.raises(OrganizerError, match="o modo data não usa regras"):
        organize(OrganizerOptions(source, destination, None))
    assert (source / "a.txt").exists()


def test_destination_under_a_file_reports_the_destination(tmp_path: Path) -> None:
    source, _ = _source_with(tmp_path, "a.txt")
    (tmp_path / "arquivo").write_text("x")
    with pytest.raises(NotADirectoryError) as error:
        organize(OrganizerOptions(source, tmp_path / "arquivo" / "dest", Mode.TYPE))
    assert "sortsafe.toml" not in str(error.value)


def _photo_inside_destination(tmp_path: Path, *folder: str) -> tuple[Path, Path, Path]:
    """Destino `D` com a origem dentro dele, em `D/<folder...>`, contendo `foto.jpg`."""
    destination = tmp_path / "D"
    source = destination.joinpath(*folder)
    source.mkdir(parents=True)
    photo = source / "foto.jpg"
    photo.write_text("foto")
    _set_mtime(photo, 2024, 3)
    return source, destination, photo


@pytest.mark.parametrize("dry_run", [False, True], ids=["real", "dry-run"])
@pytest.mark.parametrize(
    ("mode", "folder"),
    [(Mode.TYPE, ("Imagens",)), (Mode.HYBRID, ("Imagens", "2024", "03"))],
    ids=["tipo", "hibrido"],
)
def test_file_already_in_place_is_left_alone(
    tmp_path: Path, mode: Mode, folder: tuple[str, ...], dry_run: bool
) -> None:
    source, destination, photo = _photo_inside_destination(tmp_path, *folder)
    result = organize(OrganizerOptions(source, destination, mode, dry_run))
    assert photo.read_text() == "foto"
    assert sorted(p.name for p in source.iterdir()) == ["foto.jpg"]
    assert result == RunSummary(total=1, moved=0, skipped=0, failed=0, already_in_place=1)
    log = (destination / "sortsafe.log").read_text(encoding="utf-8")
    assert f"Já organizado {photo.resolve()}" in log
    assert "foto (1).jpg" not in log
    assert "ja_organizados=1" in log


def test_only_files_out_of_place_are_moved(tmp_path: Path) -> None:
    source, destination, photo = _photo_inside_destination(tmp_path, "Imagens")
    (source / "nota.txt").write_text("nota")
    result = organize(OrganizerOptions(source, destination, Mode.TYPE))
    assert (result.total, result.moved, result.already_in_place, result.failed) == (2, 1, 1, 0)
    assert photo.exists()
    assert (destination / "Documentos" / "nota.txt").read_text() == "nota"


def test_log_is_closed_when_listing_source_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source, destination = _source_with(tmp_path, "a.txt")
    original = Path.iterdir

    def fake(self: Path) -> Any:
        if self == source.resolve():
            raise PermissionError(errno.EACCES, "Permission denied", str(self))
        return original(self)

    # monkeypatch em vez de chmod: como root, a falta de permissão de leitura não impede listar.
    monkeypatch.setattr(Path, "iterdir", fake)
    with pytest.raises(PermissionError):
        organize(OrganizerOptions(source, destination, Mode.TYPE))
    assert logging.getLogger(f"sortsafe.{destination.resolve()}").handlers == []
    log = (destination / "sortsafe.log").read_text(encoding="utf-8")
    assert "Início:" in log
    assert "Fim: total=0" in log
    assert not (destination / ".sortsafe").exists()
    assert (source / "a.txt").exists()


def test_log_start_escapes_control_characters_in_paths(tmp_path: Path) -> None:
    source, destination = tmp_path / "ori\ngem", tmp_path / "des\ntino"
    source.mkdir()
    rules = tmp_path / "re\ngras.toml"
    rules.write_text(INVOICE_RULES)
    organize(OrganizerOptions(source, destination, Mode.TYPE, rules_path=rules))
    lines = (destination / "sortsafe.log").read_text(encoding="utf-8").splitlines()
    start = next(line for line in lines if "Início:" in line)
    assert "ori\\ngem" in start
    assert "des\\ntino" in start
    assert "re\\ngras.toml" in start
    assert len(lines) == 2


def test_ignored_rules_path_is_escaped_in_log(tmp_path: Path) -> None:
    source = tmp_path / "source"
    source.mkdir()
    destination = tmp_path / "des\ntino"
    destination.mkdir()
    (destination / "sortsafe.toml").write_text(INVOICE_RULES)
    organize(OrganizerOptions(source, destination, Mode.DATE))
    lines = (destination / "sortsafe.log").read_text(encoding="utf-8").splitlines()
    ignored = next(line for line in lines if "ignoradas no modo data" in line)
    assert "des\\ntino" in ignored
    assert len(lines) == 3


def _is_case_insensitive(folder: Path) -> bool:
    probe = folder / "Caixa"
    probe.touch()
    try:
        return (folder / "cAIXA").exists()
    finally:
        probe.unlink()


@pytest.mark.parametrize("dry_run", [False, True], ids=["real", "dry-run"])
def test_file_in_place_with_folder_in_other_case(tmp_path: Path, dry_run: bool) -> None:
    if not _is_case_insensitive(tmp_path):
        pytest.skip("só num disco que não diferencia maiúsculas (ex.: macOS)")
    source, destination, photo = _photo_inside_destination(tmp_path, "imagens")
    result = organize(OrganizerOptions(source, destination, Mode.TYPE, dry_run))
    assert sorted(p.name for p in source.iterdir()) == ["foto.jpg"]
    assert photo.read_text() == "foto"
    assert (result.moved, result.skipped, result.already_in_place) == (0, 0, 1)


def test_folder_in_other_case_is_distinct_on_case_sensitive_disk(tmp_path: Path) -> None:
    if _is_case_insensitive(tmp_path):
        pytest.skip("só num disco que diferencia maiúsculas")
    source, destination, photo = _photo_inside_destination(tmp_path, "imagens")
    result = organize(OrganizerOptions(source, destination, Mode.TYPE))
    assert (result.moved, result.already_in_place) == (1, 0)
    assert not photo.exists()
    assert (destination / "Imagens" / "foto.jpg").read_text() == "foto"


def test_symlink_to_source_folder_is_not_in_place(tmp_path: Path) -> None:
    if _is_case_insensitive(tmp_path):
        pytest.skip("precisa de Imagens e imagens lado a lado")
    source, destination, photo = _photo_inside_destination(tmp_path, "imagens")
    (destination / "Imagens").symlink_to(source, target_is_directory=True)
    result = organize(OrganizerOptions(source, destination, Mode.TYPE))
    assert (result.moved, result.already_in_place, result.failed) == (0, 0, 1)
    assert photo.read_text() == "foto"


@pytest.mark.parametrize("dry_run", [False, True])
def test_broken_and_folder_links_stay_in_source_and_are_logged(
    tmp_path: Path, dry_run: bool
) -> None:
    source, destination = tmp_path / "source", tmp_path / "destination"
    source.mkdir()
    folder = tmp_path / "pasta"
    folder.mkdir()
    (source / "quebrado.txt").symlink_to(tmp_path / "sumiu.txt")
    (source / "pasta-link").symlink_to(folder, target_is_directory=True)
    (source / "a.txt").write_text("a")
    result = organize(OrganizerOptions(source, destination, Mode.TYPE, dry_run=dry_run))
    assert (source / "quebrado.txt").is_symlink()
    assert (source / "pasta-link").is_symlink()
    assert (result.total, result.failed) == (1, 0)
    log = (destination / "sortsafe.log").read_text(encoding="utf-8")
    src = source.resolve()
    assert f"INFO Ignorado (link quebrado) {src}/quebrado.txt\n" in log
    assert f"INFO Ignorado (link para pasta) {src}/pasta-link\n" in log
    assert "Fim: total=1 " in log


def test_ignored_link_name_is_escaped_in_log(tmp_path: Path) -> None:
    source, destination = tmp_path / "source", tmp_path / "destination"
    source.mkdir()
    (source / "a\nINFO forjado").symlink_to(tmp_path / "sumiu")
    organize(OrganizerOptions(source, destination, Mode.TYPE))
    log = (destination / "sortsafe.log").read_text(encoding="utf-8")
    assert "\nINFO forjado" not in log
    assert "Ignorado (link quebrado)" in log


def test_hidden_links_are_ignored_silently(tmp_path: Path) -> None:
    source, destination = tmp_path / "source", tmp_path / "destination"
    source.mkdir()
    (source / ".quebrado").symlink_to(tmp_path / "sumiu")
    (source / ".pasta").symlink_to(tmp_path, target_is_directory=True)
    result = organize(OrganizerOptions(source, destination, Mode.TYPE))
    assert result.total == 0
    assert "Ignorado" not in (destination / "sortsafe.log").read_text(encoding="utf-8")


def test_symlink_to_file_is_still_moved_and_counted(tmp_path: Path) -> None:
    source, destination = tmp_path / "source", tmp_path / "destination"
    source.mkdir()
    real = tmp_path / "real.txt"
    real.write_text("data")
    (source / "link.txt").symlink_to(real)
    (source / "quebrado.txt").symlink_to(tmp_path / "sumiu.txt")
    result = organize(OrganizerOptions(source, destination, Mode.TYPE))
    assert (result.total, result.moved) == (1, 1)
    assert (destination / "Documentos" / "link.txt").is_symlink()
    assert "Ignorado (link quebrado)" in (destination / "sortsafe.log").read_text(encoding="utf-8")

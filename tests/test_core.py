import errno
import os
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from sortsafe import core
from sortsafe.core import (
    Mode,
    OrganizerError,
    OrganizerOptions,
    collision_safe_path,
    make_real_dirs,
    move_without_overwrite,
    organize,
    validate_paths,
)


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
    result = organize(OrganizerOptions(source, destination, mode), progress=False)
    assert (destination / expected).exists()
    assert result.moved == result.total == 1
    assert (destination / "sortsafe.log").exists()


def test_dry_run_keeps_source_files(tmp_path: Path) -> None:
    source, destination = tmp_path / "source", tmp_path / "destination"
    source.mkdir()
    file = source / "notes.txt"
    file.write_text("hello")
    result = organize(OrganizerOptions(source, destination, Mode.TYPE, True), progress=False)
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
    organize(OrganizerOptions(source, destination, Mode.TYPE), progress=False)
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
    result = organize(OrganizerOptions(source, destination, Mode.TYPE), progress=False)
    assert result.total == result.moved == 1
    assert (source / ".DS_Store").exists()
    assert not (destination / "Outros").exists()


def test_symlink_is_moved_as_link(tmp_path: Path) -> None:
    source, destination = tmp_path / "source", tmp_path / "destination"
    source.mkdir()
    real = tmp_path / "real.txt"
    real.write_text("data")
    (source / "link.txt").symlink_to(real)
    organize(OrganizerOptions(source, destination, Mode.TYPE), progress=False)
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


def test_dry_run_predicts_collisions_within_batch(tmp_path: Path) -> None:
    source, destination = tmp_path / "source", tmp_path / "destination"
    source.mkdir()
    existing = destination / "Documentos" / "report.txt"
    existing.parent.mkdir(parents=True)
    existing.write_text("old")
    (source / "report.txt").write_text("new")
    (source / "report (1).txt").write_text("other")
    organize(OrganizerOptions(source, destination, Mode.TYPE, True), progress=False)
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
    original = core.move_without_overwrite

    def fake(source: Path, target: Path) -> None:
        if source.name == "bad.txt":
            raise PermissionError("sem permissão")
        original(source, target)

    monkeypatch.setattr(core, "move_without_overwrite", fake)


def test_file_failure_is_counted_without_stopping_batch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source, destination = _source_with(tmp_path, "a.txt", "bad.txt", "c.txt")
    _fail_on_bad(monkeypatch)
    result = organize(OrganizerOptions(source, destination, Mode.TYPE), progress=False)
    assert (result.total, result.moved, result.failed) == (3, 2, 1)
    assert (source / "bad.txt").exists()
    assert "Falha ao processar" in (destination / "sortsafe.log").read_text(encoding="utf-8")


@pytest.mark.parametrize(
    ("name", "category"),
    [("data.xyz", "Outros"), ("semextensao", "Outros"), ("FOTO.PNG", "Imagens")],
)
def test_category_by_extension(tmp_path: Path, name: str, category: str) -> None:
    source, destination = _source_with(tmp_path, name)
    organize(OrganizerOptions(source, destination, Mode.TYPE), progress=False)
    assert (destination / category / name).exists()


def test_subfolders_are_left_untouched(tmp_path: Path) -> None:
    source, destination = _source_with(tmp_path, "a.txt")
    nested = source / "sub" / "inner.txt"
    nested.parent.mkdir()
    nested.write_text("x")
    result = organize(OrganizerOptions(source, destination, Mode.TYPE), progress=False)
    assert result.total == 1
    assert nested.exists()


def test_empty_source(tmp_path: Path) -> None:
    source, destination = _source_with(tmp_path)
    result = organize(OrganizerOptions(source, destination, Mode.HYBRID), progress=False)
    assert result == core.RunSummary(total=0, moved=0, skipped=0, failed=0)
    assert (destination / "sortsafe.log").exists()


def test_dry_run_creates_no_category_folders(tmp_path: Path) -> None:
    source, destination = _source_with(tmp_path, "a.txt", "b.png")
    organize(OrganizerOptions(source, destination, Mode.HYBRID, True), progress=False)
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
        organize(OrganizerOptions(source, destination, Mode.TYPE), progress=False)
    assert victim.read_text() == "original"
    assert (source / "a.txt").exists()


def test_log_escapes_control_characters_in_names(tmp_path: Path) -> None:
    source, destination = _source_with(tmp_path, "x\nINJETADO.txt")
    organize(OrganizerOptions(source, destination, Mode.TYPE), progress=False)
    log = (destination / "sortsafe.log").read_text(encoding="utf-8")
    assert not any(line.startswith("INJETADO") for line in log.splitlines())
    assert "x\\nINJETADO.txt" in log


def test_refuses_category_folder_that_is_a_symlink(tmp_path: Path) -> None:
    source, destination = _source_with(tmp_path, "a.txt")
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    destination.mkdir()
    (destination / "Documentos").symlink_to(elsewhere, target_is_directory=True)
    result = organize(OrganizerOptions(source, destination, Mode.TYPE), progress=False)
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
    original_copy = core.shutil.copyfileobj

    def copy_then_swap(fsrc: Any, fdst: Any) -> None:
        original_copy(fsrc, fdst)
        dst.unlink()
        dst.symlink_to(victim)

    monkeypatch.setattr(core.shutil, "copyfileobj", copy_then_swap)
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

from datetime import datetime
from pathlib import Path

import pytest

from organizador_arquivos.core import (
    Mode,
    OrganizerError,
    OrganizerOptions,
    organize,
    validate_paths,
)


def _set_mtime(path: Path, year: int, month: int) -> None:
    timestamp = datetime(year, month, 15).timestamp()
    path.touch()
    import os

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
    assert (destination / "organizador.log").exists()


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

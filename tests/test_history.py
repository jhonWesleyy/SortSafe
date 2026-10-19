import json
import os
import re
import stat
from pathlib import Path
from typing import Any

from sortsafe.core import Mode, OrganizerOptions, organize


def _source_with(tmp_path: Path, *names: str) -> tuple[Path, Path]:
    source, destination = tmp_path / "source", tmp_path / "destination"
    source.mkdir()
    for name in names:
        (source / name).write_text(name)
    return source, destination


def _records(destination: Path) -> list[Path]:
    return sorted((destination / ".sortsafe" / "execucoes").glob("*.jsonl"))


def _lines(record: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in record.read_text(encoding="utf-8").splitlines()]


def test_organize_writes_run_record(tmp_path: Path) -> None:
    source, destination = _source_with(tmp_path, "a.txt", "b.png")
    organize(OrganizerOptions(source, destination, Mode.HYBRID), progress=False)
    records = _records(destination)
    assert len(records) == 1
    lines = _lines(records[0])
    assert lines[0] | {"id": None, "inicio": None} == {
        "tipo": "execucao",
        "versao": 1,
        "id": None,
        "inicio": None,
        "origem": str(source.resolve()),
        "destino": str(destination.resolve()),
        "modo": "hibrido",
    }
    assert re.fullmatch(r"\d{8}-\d{6}-[0-9a-f]{6}", lines[0]["id"])
    assert records[0].name == f"{lines[0]['id']}.jsonl"
    moves = [line for line in lines if line["tipo"] == "movido"]
    assert {line["de"] for line in moves} == {
        str(source.resolve() / "a.txt"),
        str(source.resolve() / "b.png"),
    }
    assert all(Path(line["para"]).is_file() for line in moves)
    folders = [Path(line["caminho"]) for line in lines if line["tipo"] == "pasta"]
    assert destination.resolve() / "Documentos" in folders
    assert all(folder.is_dir() for folder in folders)


def test_no_record_for_dry_run_or_empty_source(tmp_path: Path) -> None:
    source, destination = _source_with(tmp_path, "a.txt")
    organize(OrganizerOptions(source, destination, Mode.TYPE, True), progress=False)
    assert _records(destination) == []
    empty, other = tmp_path / "empty", tmp_path / "other"
    empty.mkdir()
    organize(OrganizerOptions(empty, other, Mode.TYPE), progress=False)
    assert _records(other) == []


def test_record_permissions_ignore_permissive_umask(tmp_path: Path) -> None:
    source, destination = _source_with(tmp_path, "a.txt")
    old = os.umask(0o002)
    try:
        organize(OrganizerOptions(source, destination, Mode.TYPE), progress=False)
    finally:
        os.umask(old)
    assert stat.S_IMODE((destination / ".sortsafe").stat().st_mode) == 0o700
    assert stat.S_IMODE((destination / ".sortsafe" / "execucoes").stat().st_mode) == 0o700
    assert stat.S_IMODE(_records(destination)[0].stat().st_mode) == 0o600


def test_record_refuses_symlinked_sortsafe_dir(tmp_path: Path) -> None:
    source, destination = _source_with(tmp_path, "a.txt")
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    destination.mkdir()
    (destination / ".sortsafe").symlink_to(elsewhere)
    result = organize(OrganizerOptions(source, destination, Mode.TYPE), progress=False)
    assert result.failed == 1
    assert result.moved == 0
    assert list(elsewhere.iterdir()) == []
    assert (source / "a.txt").exists()

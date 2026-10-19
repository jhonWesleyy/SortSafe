import json
import os
import re
import stat
from pathlib import Path
from typing import Any

import pytest

from sortsafe.core import Mode, OrganizerError, OrganizerOptions, organize
from sortsafe.history import index_dir, load_pending_run, mark_undone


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


OLD_ID, NEW_ID = "20260101-120000-aaaaaa", "20260102-120000-bbbbbb"


def _header(run_id: str, source: Path, destination: Path) -> dict[str, Any]:
    return {
        "tipo": "execucao",
        "versao": 1,
        "id": run_id,
        "inicio": "2026-01-01T12:00:00-03:00",
        "origem": str(source),
        "destino": str(destination),
        "modo": "tipo",
    }


def _write_index(run_id: str, source: Path, destination: Path) -> None:
    folder = index_dir()
    folder.mkdir(parents=True, exist_ok=True)
    entry = {"id": run_id, "origem": str(source), "destino": str(destination)}
    (folder / f"{run_id}.json").write_text(json.dumps(entry) + "\n", encoding="utf-8")
    os.chmod(folder / f"{run_id}.json", 0o600)


def _write_record(destination: Path, run_id: str, lines: list[dict[str, Any]]) -> Path:
    header = lines[0]
    _write_index(run_id, Path(header["origem"]), Path(header["destino"]))
    folder = destination / ".sortsafe" / "execucoes"
    folder.mkdir(parents=True, exist_ok=True)
    os.chmod(destination / ".sortsafe", 0o700)
    os.chmod(folder, 0o700)
    record = folder / f"{run_id}.jsonl"
    record.write_text("".join(json.dumps(line) + "\n" for line in lines), encoding="utf-8")
    os.chmod(record, 0o600)
    return record


def _valid_lines(run_id: str, source: Path, destination: Path) -> list[dict[str, Any]]:
    return [
        _header(run_id, source, destination),
        {"tipo": "pasta", "caminho": str(destination / "Documentos")},
        {
            "tipo": "movido",
            "de": str(source / "a.txt"),
            "para": str(destination / "Documentos" / "a.txt"),
        },
    ]


def _dirs(tmp_path: Path) -> tuple[Path, Path]:
    return tmp_path / "source", tmp_path / "destination"


def test_load_pending_run_returns_latest_not_undone(tmp_path: Path) -> None:
    source, destination = _dirs(tmp_path)
    _write_record(destination, OLD_ID, _valid_lines(OLD_ID, source, destination))
    undone = [*_valid_lines(NEW_ID, source, destination), {"tipo": "desfeita", "em": "x"}]
    _write_record(destination, NEW_ID, undone)
    record = load_pending_run(destination)
    assert record is not None
    assert record.run_id == OLD_ID
    assert record.source == source
    assert record.destination == destination
    assert record.moves == [(source / "a.txt", destination / "Documentos" / "a.txt")]
    assert record.created_dirs == [destination / "Documentos"]


def test_load_pending_run_none_without_records(tmp_path: Path) -> None:
    assert load_pending_run(tmp_path) is None


@pytest.mark.parametrize(
    "bad",
    [
        {"tipo": "movido", "de": "/etc/passwd", "para": "<dest>/Documentos/a.txt"},
        {"tipo": "movido", "de": "<src>/a.txt", "para": "/tmp/fora/a.txt"},
        {"tipo": "movido", "de": "<src>/a.txt", "para": "<dest>/../fora/a.txt"},
        {"tipo": "movido", "de": "<src>/sub/a.txt", "para": "<dest>/Documentos/a.txt"},
        {"tipo": "movido", "de": "<src>/a.txt", "para": "<dest>"},
        {"tipo": "pasta", "caminho": "/tmp/fora"},
        {"tipo": "outro"},
    ],
)
def test_load_pending_run_rejects_tampered_record(tmp_path: Path, bad: dict[str, str]) -> None:
    source, destination = _dirs(tmp_path)
    line = {
        key: value.replace("<src>", str(source)).replace("<dest>", str(destination))
        for key, value in bad.items()
    }
    _write_record(destination, OLD_ID, [*_valid_lines(OLD_ID, source, destination), line])
    with pytest.raises(OrganizerError):
        load_pending_run(destination)


def test_load_pending_run_rejects_malformed_json(tmp_path: Path) -> None:
    source, destination = _dirs(tmp_path)
    record = _write_record(destination, OLD_ID, _valid_lines(OLD_ID, source, destination))
    with record.open("a", encoding="utf-8") as file:
        file.write("{nao e json\n")
    with pytest.raises(OrganizerError):
        load_pending_run(destination)


def test_load_pending_run_rejects_group_writable_record(tmp_path: Path) -> None:
    source, destination = _dirs(tmp_path)
    record = _write_record(destination, OLD_ID, _valid_lines(OLD_ID, source, destination))
    os.chmod(record, 0o620)
    with pytest.raises(OrganizerError, match="permiss"):
        load_pending_run(destination)


def test_load_pending_run_rejects_symlinked_record(tmp_path: Path) -> None:
    source, destination = _dirs(tmp_path)
    real = _write_record(tmp_path / "other", OLD_ID, _valid_lines(OLD_ID, source, destination))
    folder = destination / ".sortsafe" / "execucoes"
    folder.mkdir(parents=True)
    os.chmod(destination / ".sortsafe", 0o700)
    os.chmod(folder, 0o700)
    (folder / f"{OLD_ID}.jsonl").symlink_to(real)
    with pytest.raises(OrganizerError, match="link simbólico"):
        load_pending_run(destination)


def test_load_pending_run_rejects_other_destination(tmp_path: Path) -> None:
    source, destination = _dirs(tmp_path)
    lines = _valid_lines(OLD_ID, source, destination)
    lines[0]["destino"] = str(tmp_path / "outro")
    _write_record(destination, OLD_ID, lines)
    with pytest.raises(OrganizerError):
        load_pending_run(destination)


def test_mark_undone_moves_stack_back(tmp_path: Path) -> None:
    source, destination = _dirs(tmp_path)
    _write_record(destination, OLD_ID, _valid_lines(OLD_ID, source, destination))
    _write_record(destination, NEW_ID, _valid_lines(NEW_ID, source, destination))
    record = load_pending_run(destination)
    assert record is not None and record.run_id == NEW_ID
    mark_undone(record, returned=1, not_found=0, failed=0)
    last = _lines(record.path)[-1]
    assert last | {"em": None} == {
        "tipo": "desfeita",
        "em": None,
        "devolvidos": 1,
        "nao_encontrados": 0,
        "falhas": 0,
    }
    previous = load_pending_run(destination)
    assert previous is not None and previous.run_id == OLD_ID


def test_organize_registers_run_in_index(tmp_path: Path) -> None:
    source, destination = _source_with(tmp_path, "a.txt")
    organize(OrganizerOptions(source, destination, Mode.TYPE), progress=False)
    run_id = _lines(_records(destination)[0])[0]["id"]
    entry = index_dir() / f"{run_id}.json"
    assert json.loads(entry.read_text(encoding="utf-8")) == {
        "id": run_id,
        "origem": str(source.resolve()),
        "destino": str(destination.resolve()),
    }
    assert stat.S_IMODE(entry.stat().st_mode) == 0o600
    assert stat.S_IMODE(index_dir().stat().st_mode) == 0o700


def test_index_dir_follows_xdg_state_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    assert index_dir() == tmp_path / "sortsafe" / "execucoes"


def test_load_pending_run_rejects_record_missing_from_index(tmp_path: Path) -> None:
    source, destination = _dirs(tmp_path)
    _write_record(destination, OLD_ID, _valid_lines(OLD_ID, source, destination))
    (index_dir() / f"{OLD_ID}.json").unlink()
    with pytest.raises(OrganizerError, match="índice"):
        load_pending_run(destination)


def test_load_pending_run_rejects_forged_origin(tmp_path: Path) -> None:
    source, destination = _dirs(tmp_path)
    _write_record(destination, OLD_ID, _valid_lines(OLD_ID, source, destination))
    forged = tmp_path / "home" / ".ssh"
    lines = [
        _header(OLD_ID, forged, destination),
        {"tipo": "movido", "de": str(forged / "authorized_keys"), "para": str(destination / "x")},
    ]
    record = destination / ".sortsafe" / "execucoes" / f"{OLD_ID}.jsonl"
    record.write_text("".join(json.dumps(line) + "\n" for line in lines), encoding="utf-8")
    with pytest.raises(OrganizerError, match="índice"):
        load_pending_run(destination)


def test_load_pending_run_rejects_malformed_run_id(tmp_path: Path) -> None:
    source, destination = _dirs(tmp_path)
    lines = _valid_lines(OLD_ID, source, destination)
    lines[0]["id"] = "../../fora"
    _write_record(destination, OLD_ID, lines)
    with pytest.raises(OrganizerError, match="identificador"):
        load_pending_run(destination)

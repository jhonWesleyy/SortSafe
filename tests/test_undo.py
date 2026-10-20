import json
import os
import shutil
from pathlib import Path

import pytest

from sortsafe import fs
from sortsafe import undo as undo_module
from sortsafe.domain.categories import Mode
from sortsafe.domain.errors import NothingToUndoError
from sortsafe.history import index_dir, load_pending_run
from sortsafe.organize import OrganizerOptions, organize
from sortsafe.undo import undo


def _organize(
    tmp_path: Path, *names: str, mode: Mode = Mode.TYPE, folder: str = "source"
) -> tuple[Path, Path]:
    source, destination = tmp_path / folder, tmp_path / "destination"
    source.mkdir()
    for name in names:
        (source / name).write_text(name)
    organize(OrganizerOptions(source, destination, mode))
    return source.resolve(), destination.resolve()


def test_undo_returns_files_and_removes_created_dirs(tmp_path: Path) -> None:
    source, destination = _organize(tmp_path, "a.txt", "b.png", mode=Mode.HYBRID)
    summary = undo(destination)
    assert (summary.returned, summary.not_found, summary.failed) == (2, [], [])
    assert summary.source == source
    assert sorted(p.name for p in source.iterdir()) == ["a.txt", "b.png"]
    assert sorted(p.name for p in destination.iterdir()) == [".sortsafe", "sortsafe.log"]
    log = (destination / "sortsafe.log").read_text(encoding="utf-8")
    assert "Devolvido" in log
    assert "Fim desfazer: devolvidos=2 nao_encontrados=0 falhas=0" in log


def test_undo_keeps_dirs_that_existed_before(tmp_path: Path) -> None:
    (tmp_path / "destination" / "Documentos").mkdir(parents=True)
    (tmp_path / "destination" / "Documentos" / "old.txt").write_text("old")
    source, destination = _organize(tmp_path, "a.txt")
    undo(destination)
    assert (source / "a.txt").exists()
    assert (destination / "Documentos" / "old.txt").read_text() == "old"


def test_undo_is_a_stack(tmp_path: Path) -> None:
    first, destination = _organize(tmp_path, "a.txt", folder="first")
    second, _ = _organize(tmp_path, "b.txt", folder="second")
    assert undo(destination).source == second
    assert (second / "b.txt").exists()
    assert (destination / "Documentos" / "a.txt").exists()
    assert undo(destination).source == first
    assert (first / "a.txt").exists()
    with pytest.raises(NothingToUndoError):
        undo(destination)


def test_undo_suffixes_when_original_place_taken(tmp_path: Path) -> None:
    source, destination = _organize(tmp_path, "a.txt")
    (source / "a.txt").write_text("novo")
    summary = undo(destination)
    assert summary.returned == 1
    assert (source / "a.txt").read_text() == "novo"
    assert (source / "a (1).txt").read_text() == "a.txt"


def test_undo_skips_missing_files(tmp_path: Path) -> None:
    source, destination = _organize(tmp_path, "a.txt", "b.txt")
    missing = destination / "Documentos" / "a.txt"
    missing.unlink()
    summary = undo(destination)
    assert (summary.returned, summary.not_found, summary.failed) == (1, [missing], [])
    assert (source / "b.txt").exists()
    assert load_pending_run(destination) is None


def test_undo_returns_edited_files(tmp_path: Path) -> None:
    source, destination = _organize(tmp_path, "a.txt")
    (destination / "Documentos" / "a.txt").write_text("editado")
    undo(destination)
    assert (source / "a.txt").read_text() == "editado"


def test_undo_returns_dangling_symlink_as_link(tmp_path: Path) -> None:
    target = tmp_path / "alvo.txt"
    target.write_text("alvo")
    source = tmp_path / "source"
    source.mkdir()
    (source / "link.txt").symlink_to(target)
    destination = tmp_path / "destination"
    organize(OrganizerOptions(source, destination, Mode.TYPE))
    target.unlink()
    summary = undo(destination)
    assert summary.returned == 1
    assert (source / "link.txt").is_symlink()
    assert os.readlink(source / "link.txt") == str(target)


def test_undo_refuses_symlinked_folder_in_path(tmp_path: Path) -> None:
    source, destination = _organize(tmp_path, "a.txt")
    shutil.rmtree(destination / "Documentos")
    other = tmp_path / "other"
    other.mkdir()
    (other / "a.txt").write_text("secreto")
    (destination / "Documentos").symlink_to(other)
    summary = undo(destination)
    assert summary.failed == [destination / "Documentos" / "a.txt"]
    assert summary.returned == 0
    assert (other / "a.txt").read_text() == "secreto"
    assert not (source / "a.txt").exists()


def test_undo_recreates_missing_source(tmp_path: Path) -> None:
    source, destination = _organize(tmp_path, "a.txt")
    source.rmdir()
    undo(destination)
    assert (source / "a.txt").read_text() == "a.txt"


def test_undo_roundtrips_unusual_names(tmp_path: Path) -> None:
    names = ["x\nINJETADO.txt"]
    source = tmp_path / "source"
    source.mkdir()
    try:
        (source / os.fsdecode(b"bad\xff.txt")).write_text("bad")
        names.append(os.fsdecode(b"bad\xff.txt"))
    except OSError:
        pass  # Sistemas como o APFS recusam nomes que não são UTF-8.
    for name in names:
        (source / name).write_bytes(os.fsencode(name))
    destination = tmp_path / "destination"
    organize(OrganizerOptions(source, destination, Mode.TYPE))
    assert not any(source.iterdir())
    summary = undo(destination)
    assert summary.returned == len(names)
    assert sorted(p.name for p in source.iterdir()) == sorted(names)


def test_undo_after_interrupted_organize(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    source, destination = tmp_path / "source", tmp_path / "destination"
    source.mkdir()
    for name in ("a.txt", "b.txt"):
        (source / name).write_text(name)
    original = fs.move_without_overwrite

    def interrupt_on_b(src: Path, target: Path) -> None:
        if src.name == "b.txt":
            raise KeyboardInterrupt
        original(src, target)

    monkeypatch.setattr(fs, "move_without_overwrite", interrupt_on_b)
    with pytest.raises(KeyboardInterrupt):
        organize(OrganizerOptions(source, destination, Mode.TYPE))
    monkeypatch.setattr(fs, "move_without_overwrite", original)
    summary = undo(destination)
    assert summary.returned == 1
    assert sorted(p.name for p in source.iterdir()) == ["a.txt", "b.txt"]


def test_undo_dry_run_changes_nothing(tmp_path: Path) -> None:
    source, destination = _organize(tmp_path, "a.txt")
    (source / "a.txt").write_text("novo")
    summary = undo(destination, dry_run=True)
    assert summary.dry_run is True
    assert summary.returned == 1
    assert (destination / "Documentos" / "a.txt").exists()
    assert load_pending_run(destination) is not None
    log = (destination / "sortsafe.log").read_text(encoding="utf-8")
    assert "SIMULAÇÃO devolver" in log
    assert "a (1).txt" in log


def test_undo_without_records_raises(tmp_path: Path) -> None:
    with pytest.raises(NothingToUndoError, match="Nada para desfazer em"):
        undo(tmp_path)


def test_undo_cleanup_does_not_follow_symlinked_folder(tmp_path: Path) -> None:
    source, destination = _organize(tmp_path, "a.txt", mode=Mode.HYBRID)
    year = next((destination / "Documentos").iterdir()).name
    shutil.rmtree(destination / "Documentos")
    home = tmp_path / "home"
    (home / year).mkdir(parents=True)
    for month in range(1, 13):
        (home / year / f"{month:02d}").mkdir()
    (destination / "Documentos").symlink_to(home)
    summary = undo(destination)
    assert len(summary.not_found) == 1
    assert len(list((home / year).iterdir())) == 12
    assert not (source / "a.txt").exists()


def _fail_mark(*_args: object, **_kwargs: object) -> None:
    raise OSError(28, "No space left on device")


def test_undo_reports_mark_failure(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    source, destination = _organize(tmp_path, "a.txt")
    monkeypatch.setattr(undo_module, "mark_undone", _fail_mark)
    summary = undo(destination)
    assert summary.returned == 1
    assert summary.mark_error is not None and "No space left" in summary.mark_error
    assert (source / "a.txt").exists()


def test_undo_after_run_with_rules(tmp_path: Path) -> None:
    source, destination = tmp_path / "source", tmp_path / "destination"
    source.mkdir()
    destination.mkdir()
    (source / "a.txt").write_text("a")
    (destination / "sortsafe.toml").write_text(
        'versao = 1\n[[regras]]\npasta = "A/B"\nextensoes = ".txt"\n'
    )
    organize(OrganizerOptions(source, destination, Mode.TYPE))
    assert (destination / "A" / "B" / "a.txt").exists()
    undo(destination)
    assert (source / "a.txt").exists()
    assert not (destination / "A").exists()


def _write_private(path: Path, text: str) -> None:
    """Cria o arquivo já com 0o600, como o RunRecorder faz, sem passar por outro modo."""
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with open(fd, "w", encoding="utf-8") as file:
        file.write(text)


def test_golden_record_is_undoable(tmp_path: Path) -> None:
    """Caracteriza o formato atual do registro: escrito à mão, ainda precisa ser desfazível."""
    base = tmp_path.resolve()
    source, destination = base / "source", base / "destination"
    source.mkdir()
    target = destination / "Documentos" / "a.txt"
    target.parent.mkdir(parents=True)
    target.write_text("a")
    run_id = "20261018-143005-0a1b2c"
    lines = [
        {
            "tipo": "execucao",
            "versao": 1,
            "id": run_id,
            "inicio": "2026-10-18T14:30:05-03:00",
            "origem": str(source),
            "destino": str(destination),
            "modo": "tipo",
        },
        {"tipo": "pasta", "caminho": str(target.parent)},
        {"tipo": "movido", "de": str(source / "a.txt"), "para": str(target)},
    ]
    records = destination / ".sortsafe" / "execucoes"
    records.mkdir(parents=True)
    for folder in (records.parent, records):
        folder.chmod(0o700)
    _write_private(records / f"{run_id}.jsonl", "".join(json.dumps(line) + "\n" for line in lines))
    index = index_dir()
    index.mkdir(parents=True)
    for folder in (index.parent, index):
        folder.chmod(0o700)
    entry = {"id": run_id, "origem": str(source), "destino": str(destination)}
    _write_private(index / f"{run_id}.json", json.dumps(entry) + "\n")

    summary = undo(destination)

    assert (summary.returned, summary.not_found, summary.failed) == (1, [], [])
    assert (source / "a.txt").read_text() == "a"
    assert not target.parent.exists()


def test_undo_reports_progress(tmp_path: Path) -> None:
    _source, destination = _organize(tmp_path, "a.txt", "b.txt")
    calls: list[tuple[int, int]] = []
    undo(destination, on_progress=lambda current, total: calls.append((current, total)))
    assert calls == [(1, 2), (2, 2)]

"""Desfaz a execução mais recente ainda não desfeita de um destino."""

import logging
import os
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from sortsafe.domain.errors import NothingToUndoError, OrganizerError
from sortsafe.domain.records import RunRecord
from sortsafe.fs import check_real_dirs, collision_safe_path, move_to_free_path
from sortsafe.history import load_pending_run, mark_undone
from sortsafe.log import close_log, configure_log, printable


@dataclass(frozen=True)
class UndoSummary:
    run_id: str
    source: Path
    returned: int
    not_found: list[Path]
    failed: list[Path]
    dry_run: bool
    # Motivo, se os arquivos voltaram mas a execução não pôde ser marcada como desfeita.
    mark_error: str | None = None


@dataclass
class _Undo:
    """Estado de um desfazer: o que os passos por arquivo precisam e os resultados."""

    destination: Path
    dry_run: bool
    logger: logging.Logger
    returned: int = 0
    not_found: list[Path] = field(default_factory=list[Path])
    failed: list[Path] = field(default_factory=list[Path])
    # Alvos já previstos no dry-run, como na organização.
    reserved: set[Path] = field(default_factory=set[Path])


def _return_file(run: _Undo, original: Path, current: Path) -> None:
    check_real_dirs(run.destination, current.parent)
    if run.dry_run:
        target = collision_safe_path(original, run.reserved)
        run.reserved.add(target)
        run.logger.info("SIMULAÇÃO devolver %s -> %s", printable(current), printable(target))
    else:
        original.parent.mkdir(parents=True, exist_ok=True)
        target = move_to_free_path(current, original)
        run.logger.info("Devolvido %s -> %s", printable(current), printable(target))
    run.returned += 1


def _process_move(run: _Undo, original: Path, current: Path) -> None:
    """Devolve (ou simula) um arquivo; falhas de `OSError` são contadas sem parar o lote."""
    try:
        if not os.path.lexists(current):
            run.logger.warning("Não encontrado %s", printable(current))
            run.not_found.append(current)
        else:
            _return_file(run, original, current)
    except OSError as exc:
        run.logger.exception("Falha ao devolver %s: %s", printable(current), exc)
        run.failed.append(current)


def _remove_empty_dirs(run: _Undo, created_dirs: list[Path]) -> None:
    # Da mais funda para a mais rasa; rmdir só remove pastas vazias.
    for folder in sorted(created_dirs, key=lambda p: len(p.parts), reverse=True):
        try:
            # Sem seguir uma pasta trocada por link depois da organização.
            check_real_dirs(run.destination, folder)
            os.rmdir(folder)
        except OSError:
            pass


def _mark_done(run: _Undo, record: RunRecord) -> str | None:
    """Marca a execução como desfeita; devolve o motivo se não conseguir."""
    try:
        mark_undone(
            record, returned=run.returned, not_found=len(run.not_found), failed=len(run.failed)
        )
    except OSError as exc:
        run.logger.exception("Falha ao marcar a execução como desfeita: %s", exc)
        return str(exc)
    return None


def _log_end(run: _Undo) -> None:
    run.logger.info(
        "Fim desfazer: devolvidos=%d nao_encontrados=%d falhas=%d",
        run.returned,
        len(run.not_found),
        len(run.failed),
    )


def undo(
    destination: Path,
    *,
    dry_run: bool = False,
    on_progress: Callable[[int, int], None] | None = None,
) -> UndoSummary:
    """Devolve à origem os arquivos da execução mais recente ainda não desfeita."""
    destination = destination.expanduser().resolve()
    if not destination.is_dir():
        raise OrganizerError(f"O destino não existe ou não é uma pasta: {destination}")
    record = load_pending_run(destination)
    if record is None:
        raise NothingToUndoError(destination)
    logger = configure_log(destination)
    run = _Undo(destination, dry_run, logger)
    mark_error: str | None = None
    total = len(record.moves)
    logger.info(
        "Início desfazer: execução=%s origem=%s dry_run=%s",
        record.run_id,
        printable(record.source),
        dry_run,
    )
    try:
        for index, (original, current) in enumerate(reversed(record.moves), start=1):
            _process_move(run, original, current)
            if on_progress:
                on_progress(index, total)
        if not dry_run:
            _remove_empty_dirs(run, record.created_dirs)
            mark_error = _mark_done(run, record)
    finally:
        _log_end(run)
        close_log(logger)
    return UndoSummary(
        record.run_id, record.source, run.returned, run.not_found, run.failed, dry_run, mark_error
    )

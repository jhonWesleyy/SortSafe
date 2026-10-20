"""Desfaz a execução mais recente ainda não desfeita de um destino."""

import os
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from sortsafe.domain.errors import NothingToUndoError, OrganizerError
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
    returned = 0
    not_found: list[Path] = []
    failed: list[Path] = []
    # Alvos já previstos no dry-run, como na organização.
    reserved: set[Path] = set()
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
            try:
                if not os.path.lexists(current):
                    logger.warning("Não encontrado %s", printable(current))
                    not_found.append(current)
                else:
                    check_real_dirs(destination, current.parent)
                    if dry_run:
                        target = collision_safe_path(original, reserved)
                        reserved.add(target)
                        logger.info(
                            "SIMULAÇÃO devolver %s -> %s", printable(current), printable(target)
                        )
                    else:
                        original.parent.mkdir(parents=True, exist_ok=True)
                        target = move_to_free_path(current, original)
                        logger.info("Devolvido %s -> %s", printable(current), printable(target))
                    returned += 1
            except OSError as exc:
                logger.exception("Falha ao devolver %s: %s", printable(current), exc)
                failed.append(current)
            if on_progress:
                on_progress(index, total)
        if not dry_run:
            # Da mais funda para a mais rasa; rmdir só remove pastas vazias.
            for folder in sorted(record.created_dirs, key=lambda p: len(p.parts), reverse=True):
                try:
                    # Sem seguir uma pasta trocada por link depois da organização.
                    check_real_dirs(destination, folder)
                    os.rmdir(folder)
                except OSError:
                    pass
            try:
                mark_undone(record, returned=returned, not_found=len(not_found), failed=len(failed))
            except OSError as exc:
                logger.exception("Falha ao marcar a execução como desfeita: %s", exc)
                mark_error = str(exc)
    finally:
        logger.info(
            "Fim desfazer: devolvidos=%d nao_encontrados=%d falhas=%d",
            returned,
            len(not_found),
            len(failed),
        )
        close_log(logger)
    return UndoSummary(
        record.run_id, record.source, returned, not_found, failed, dry_run, mark_error
    )

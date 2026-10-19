"""Desfaz a execução mais recente ainda não desfeita de um destino."""

from __future__ import annotations

import os
import stat
from dataclasses import dataclass
from pathlib import Path

from sortsafe.core import (
    OrganizerError,
    close_log,
    collision_safe_path,
    configure_log,
    move_to_free_path,
    printable,
    show_progress,
)
from sortsafe.history import load_pending_run, mark_undone


class NothingToUndoError(OrganizerError):
    """Não há execução pendente para desfazer no destino."""

    def __init__(self, destination: Path) -> None:
        super().__init__(f"Nada para desfazer em {destination}.")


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


def _check_real_dirs(destination: Path, folder: Path) -> None:
    """Exige que toda pasta entre o destino e `folder` seja pasta real, sem criar nada."""
    current = destination
    for part in folder.relative_to(destination).parts:
        current = current / part
        if not stat.S_ISDIR(os.lstat(current).st_mode):
            raise NotADirectoryError(
                f"Por segurança, a pasta de destino não pode ser link simbólico: {current}"
            )


def undo(destination: Path, *, dry_run: bool = False, progress: bool = True) -> UndoSummary:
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
                    _check_real_dirs(destination, current.parent)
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
            if progress:
                show_progress(index, total)
        if not dry_run:
            # Da mais funda para a mais rasa; rmdir só remove pastas vazias.
            for folder in sorted(record.created_dirs, key=lambda p: len(p.parts), reverse=True):
                try:
                    # Sem seguir uma pasta trocada por link depois da organização.
                    _check_real_dirs(destination, folder)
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

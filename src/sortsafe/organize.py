"""Caso de uso: organiza os arquivos de uma pasta."""

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from sortsafe.domain.categories import Mode
from sortsafe.domain.errors import OrganizerError
from sortsafe.domain.planning import target_parts
from sortsafe.domain.rules import Rules
from sortsafe.fs import (
    collision_safe_path,
    is_same_entry,
    list_source_files,
    make_real_dirs,
    move_to_free_path,
)
from sortsafe.history import RunRecorder
from sortsafe.log import close_log, configure_log, printable
from sortsafe.rules_file import find_rules


@dataclass(frozen=True)
class OrganizerOptions:
    source: Path
    destination: Path
    mode: Mode | None
    dry_run: bool = False
    rules_path: Path | None = None


@dataclass(frozen=True)
class RunSummary:
    total: int
    moved: int
    skipped: int
    failed: int
    already_in_place: int = 0
    rules: Path | None = None


def validate_paths(source: Path, destination: Path) -> tuple[Path, Path]:
    """Valida e normaliza caminhos antes de qualquer operação de arquivo."""
    source = source.expanduser().resolve()
    destination = destination.expanduser().resolve()
    if not source.exists():
        raise OrganizerError(f"A origem não existe: {source}")
    if not source.is_dir():
        raise OrganizerError(f"A origem não é uma pasta: {source}")
    if source == destination:
        raise OrganizerError("Origem e destino não podem ser a mesma pasta.")
    if destination.is_relative_to(source):
        raise OrganizerError("O destino não pode ficar dentro da pasta de origem.")
    if destination.exists() and not destination.is_dir():
        raise OrganizerError(f"O destino existe, mas não é uma pasta: {destination}")
    return source, destination


def _target_for(path: Path, destination: Path, mode: Mode, rules: Rules | None) -> Path:
    parts = target_parts(path.name, path.stat().st_mtime, mode, rules)
    return destination.joinpath(*parts, path.name)


@dataclass(kw_only=True)
class _Run:
    """Estado de uma execução: o que os passos por arquivo precisam e os contadores."""

    destination: Path
    mode: Mode
    rules: Rules | None
    dry_run: bool
    logger: logging.Logger
    recorder: RunRecorder
    total: int = 0
    moved: int = 0
    skipped: int = 0
    failed: int = 0
    already_in_place: int = 0
    # Alvos já previstos no dry-run, já que nada é movido e exists() não os enxerga.
    simulated: set[Path] = field(default_factory=set[Path])


def _resolve_rules_and_mode(
    options: OrganizerOptions, destination: Path
) -> tuple[Rules | None, Mode, Path | None]:
    """Carrega as regras e decide o modo; devolve também as regras ignoradas no modo data."""
    # Regras inválidas recusam a execução antes de criar ou mover qualquer coisa.
    rules = find_rules(destination, options.rules_path)
    mode = options.mode or (rules.mode if rules else None) or Mode.HYBRID
    ignored_rules: Path | None = None
    if mode is Mode.DATE and rules:
        if options.rules_path is not None:
            raise OrganizerError("As regras não se aplicam ao modo data.")
        ignored_rules, rules = rules.path, None
    return rules, mode, ignored_rules


def _simulate_file(run: _Run, item: Path, target: Path) -> None:
    target = collision_safe_path(target, run.simulated)
    run.simulated.add(target)
    run.logger.info("SIMULAÇÃO %s -> %s", printable(item), printable(target))
    run.skipped += 1


def _move_file(run: _Run, item: Path, target: Path) -> None:
    # Abre o registro antes de mover, para um problema nele não deixar um
    # arquivo movido sem registro.
    run.recorder.open()
    for folder in make_real_dirs(run.destination, target.parent):
        run.recorder.record_dir(folder)
    target = move_to_free_path(item, target)
    run.logger.info("Movido %s -> %s", printable(item), printable(target))
    run.moved += 1
    try:
        run.recorder.record_move(item, target)
    except OSError as exc:
        run.logger.error("Falha ao registrar %s no histórico: %s", printable(item), exc)


def _keep_in_place(run: _Run, item: Path) -> None:
    # Com a origem dentro do destino, o alvo pode ser o próprio arquivo: movê-lo só criaria
    # um "nome (1).ext" ao lado dele.
    run.logger.info("Já organizado %s", printable(item))
    run.already_in_place += 1


def _process_file(run: _Run, item: Path) -> None:
    """Move (ou simula) um arquivo; falhas de `OSError` são contadas sem parar o lote."""
    try:
        target = _target_for(item, run.destination, run.mode, run.rules)
        if is_same_entry(run.destination, item, target):
            _keep_in_place(run, item)
        elif run.dry_run:
            _simulate_file(run, item, target)
        else:
            _move_file(run, item, target)
    except OSError as exc:
        run.logger.exception("Falha ao processar %s: %s", printable(item), exc)
        run.failed += 1


def _open_history(run: _Run) -> None:
    # Sem histórico não há desfazer: recusa a execução antes de mover qualquer arquivo.
    try:
        run.recorder.open()
    except OSError as exc:
        raise OrganizerError(f"Não foi possível gravar o histórico do desfazer: {exc}") from exc


def _log_start(run: _Run, source: Path, ignored_rules: Path | None) -> None:
    run.logger.info(
        "Início: origem=%s destino=%s modo=%s dry_run=%s regras=%s",
        printable(source),
        printable(run.destination),
        run.mode,
        run.dry_run,
        printable(run.rules.path) if run.rules else "nenhuma",
    )
    if ignored_rules:
        run.logger.info("Regras de %s ignoradas no modo data.", printable(ignored_rules))


def _log_end(run: _Run) -> None:
    in_place = f" ja_organizados={run.already_in_place}" if run.already_in_place else ""
    run.logger.info(
        "Fim: total=%d movidos=%d simulados=%d falhas=%d%s",
        run.total,
        run.moved,
        run.skipped,
        run.failed,
        in_place,
    )


def _files_to_organize(
    files: list[Path], source: Path, rules: Rules | None
) -> tuple[list[Path], Path | None]:
    """Arquivos da origem a organizar e, se for o caso, o arquivo de regras mantido nela."""
    # O arquivo de regras passado com --regras pode estar na origem; ele não é organizado.
    kept_rules = rules.path if rules and rules.path.parent == source else None
    if kept_rules:
        files = [p for p in files if p.name != kept_rules.name]
    return files, kept_rules


def _list_files(run: _Run, source: Path) -> list[Path]:
    listing = list_source_files(source)
    for path, reason in listing.ignored:
        # Ficam na origem, sem contar no total nem como falha, inclusive no dry-run.
        run.logger.info("Ignorado (%s) %s", reason, printable(path))
    files, kept_rules = _files_to_organize(listing.files, source, run.rules)
    if kept_rules:
        run.logger.info("Arquivo de regras %s mantido na origem.", printable(kept_rules))
    run.total = len(files)
    return files


def organize(
    options: OrganizerOptions, *, on_progress: Callable[[int, int], None] | None = None
) -> RunSummary:
    """Organiza arquivos diretamente dentro da origem; subpastas e ocultos não são percorridos."""
    source, destination = validate_paths(options.source, options.destination)
    rules, mode, ignored_rules = _resolve_rules_and_mode(options, destination)
    destination.mkdir(parents=True, exist_ok=True)
    logger = configure_log(destination)
    run = _Run(
        destination=destination,
        mode=mode,
        rules=rules,
        dry_run=options.dry_run,
        logger=logger,
        recorder=RunRecorder(source, destination, mode),
    )
    try:
        _log_start(run, source, ignored_rules)
        # Dentro do try: se a listagem falhar, o log ainda é fechado.
        files = _list_files(run, source)
        if files and not options.dry_run:
            _open_history(run)
        for index, item in enumerate(files, start=1):
            _process_file(run, item)
            if on_progress:
                on_progress(index, run.total)
    finally:
        _log_end(run)
        run.recorder.close()
        close_log(logger)
    return RunSummary(
        total=run.total,
        moved=run.moved,
        skipped=run.skipped,
        failed=run.failed,
        already_in_place=run.already_in_place,
        rules=rules.path if rules else None,
    )

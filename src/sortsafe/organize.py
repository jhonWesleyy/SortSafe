"""Caso de uso: organiza os arquivos de uma pasta."""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from sortsafe.domain.categories import Mode
from sortsafe.domain.errors import OrganizerError
from sortsafe.domain.planning import target_parts
from sortsafe.domain.rules import Rules
from sortsafe.fs import collision_safe_path, list_source_files, make_real_dirs, move_to_free_path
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


def organize(
    options: OrganizerOptions, *, on_progress: Callable[[int, int], None] | None = None
) -> RunSummary:
    """Organiza arquivos diretamente dentro da origem; subpastas e ocultos não são percorridos."""
    source, destination = validate_paths(options.source, options.destination)
    # Regras inválidas recusam a execução antes de criar ou mover qualquer coisa.
    rules = find_rules(destination, options.rules_path)
    mode = options.mode or (rules.mode if rules else None) or Mode.HYBRID
    ignored_rules: Path | None = None
    if mode is Mode.DATE and rules:
        if options.rules_path is not None:
            raise OrganizerError("As regras não se aplicam ao modo data.")
        ignored_rules, rules = rules.path, None
    destination.mkdir(parents=True, exist_ok=True)
    logger = configure_log(destination)
    files = list_source_files(source)
    # O arquivo de regras passado com --regras pode estar na origem; ele não é organizado.
    kept_rules = rules.path if rules and rules.path.parent == source else None
    if kept_rules:
        files = [p for p in files if p.name != kept_rules.name]
    total = len(files)
    moved = skipped = failed = 0
    # Alvos já previstos no dry-run, já que nada é movido e exists() não os enxerga.
    simulated: set[Path] = set()
    recorder = RunRecorder(source, destination, mode)
    logger.info(
        "Início: origem=%s destino=%s modo=%s dry_run=%s regras=%s",
        source,
        destination,
        mode,
        options.dry_run,
        rules.path if rules else "nenhuma",
    )
    if ignored_rules:
        logger.info("Regras de %s ignoradas no modo data.", ignored_rules)
    if kept_rules:
        logger.info("Arquivo de regras %s mantido na origem.", printable(kept_rules))
    try:
        if files and not options.dry_run:
            # Sem histórico não há desfazer: recusa a execução antes de mover qualquer arquivo.
            try:
                recorder.open()
            except OSError as exc:
                raise OrganizerError(
                    f"Não foi possível gravar o histórico do desfazer: {exc}"
                ) from exc
        for index, item in enumerate(files, start=1):
            try:
                target = _target_for(item, destination, mode, rules)
                if options.dry_run:
                    target = collision_safe_path(target, simulated)
                    simulated.add(target)
                    logger.info("SIMULAÇÃO %s -> %s", printable(item), printable(target))
                    skipped += 1
                else:
                    # Abre o registro antes de mover, para um problema nele não deixar um
                    # arquivo movido sem registro.
                    recorder.open()
                    for folder in make_real_dirs(destination, target.parent):
                        recorder.record_dir(folder)
                    target = move_to_free_path(item, target)
                    logger.info("Movido %s -> %s", printable(item), printable(target))
                    moved += 1
                    try:
                        recorder.record_move(item, target)
                    except OSError as exc:
                        logger.error("Falha ao registrar %s no histórico: %s", printable(item), exc)
            except OSError as exc:
                logger.exception("Falha ao processar %s: %s", printable(item), exc)
                failed += 1
            if on_progress:
                on_progress(index, total)
    finally:
        logger.info(
            "Fim: total=%d movidos=%d simulados=%d falhas=%d",
            total,
            moved,
            skipped,
            failed,
        )
        recorder.close()
        close_log(logger)
    return RunSummary(
        total=total,
        moved=moved,
        skipped=skipped,
        failed=failed,
        rules=rules.path if rules else None,
    )

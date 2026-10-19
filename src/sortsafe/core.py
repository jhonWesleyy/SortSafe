"""Lógica de organização, independente da interface de linha de comando."""

from __future__ import annotations

import io
import logging
import os
import shutil
import stat
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from sortsafe.rules import Rules


class Mode(StrEnum):
    TYPE = "tipo"
    DATE = "data"
    HYBRID = "hibrido"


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


EXTENSION_TYPES: dict[str, str] = {
    ".jpg": "Imagens",
    ".jpeg": "Imagens",
    ".png": "Imagens",
    ".gif": "Imagens",
    ".webp": "Imagens",
    ".bmp": "Imagens",
    ".svg": "Imagens",
    ".pdf": "Documentos",
    ".doc": "Documentos",
    ".docx": "Documentos",
    ".odt": "Documentos",
    ".txt": "Documentos",
    ".rtf": "Documentos",
    ".xls": "Planilhas",
    ".xlsx": "Planilhas",
    ".csv": "Planilhas",
    ".ods": "Planilhas",
    ".ppt": "Apresentacoes",
    ".pptx": "Apresentacoes",
    ".odp": "Apresentacoes",
    ".mp4": "Videos",
    ".mkv": "Videos",
    ".mov": "Videos",
    ".avi": "Videos",
    ".mp3": "Audio",
    ".wav": "Audio",
    ".flac": "Audio",
    ".m4a": "Audio",
    ".zip": "Compactados",
    ".rar": "Compactados",
    ".7z": "Compactados",
    ".tar": "Compactados",
}


class OrganizerError(ValueError):
    """Erro de validação dos caminhos ou opções."""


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


def _category(path: Path) -> str:
    return EXTENSION_TYPES.get(path.suffix.lower(), "Outros")


def _target_for(path: Path, destination: Path, mode: Mode, rules: Rules | None) -> Path:
    date = datetime.fromtimestamp(path.stat().st_mtime)
    category = rules.folder_for(path.name) if rules else (_category(path),)
    parts: tuple[str, ...]
    if mode is Mode.TYPE:
        parts = category
    elif mode is Mode.DATE:
        parts = (str(date.year), f"{date.month:02d}")
    else:
        parts = (*category, str(date.year), f"{date.month:02d}")
    return destination.joinpath(*parts, path.name)


def _candidate_paths(path: Path) -> Iterator[Path]:
    yield path
    index = 1
    while True:
        yield path.with_name(f"{path.stem} ({index}){path.suffix}")
        index += 1


def collision_safe_path(path: Path, reserved: set[Path]) -> Path:
    return next(
        candidate
        for candidate in _candidate_paths(path)
        if candidate not in reserved and not os.path.lexists(candidate)
    )


def make_real_dirs(destination: Path, folder: Path) -> list[Path]:
    """Cria as subpastas do destino recusando qualquer uma que seja link simbólico.

    Devolve as pastas criadas por esta chamada, da mais rasa para a mais funda.
    """
    created: list[Path] = []
    current = destination
    for part in folder.relative_to(destination).parts:
        current = current / part
        try:
            current.mkdir()
            created.append(current)
        except FileExistsError:
            pass
        if current.is_symlink() or not current.is_dir():
            raise NotADirectoryError(
                f"Por segurança, a pasta de destino não pode ser link simbólico: {current}"
            )
    return created


def _copy_exclusive(source: Path, target: Path) -> None:
    if source.is_symlink():
        os.symlink(os.readlink(source), target)
        return
    with source.open("rb") as src, target.open("xb") as dst:
        try:
            shutil.copyfileobj(src, dst)
            dst.flush()
            # Aplica permissões e datas pelo descritor, não pelo nome: se o alvo for trocado
            # por um link simbólico, o arquivo apontado não é alterado.
            info = os.stat(src.fileno())
            os.chmod(dst.fileno(), stat.S_IMODE(info.st_mode))
            os.utime(dst.fileno(), ns=(info.st_atime_ns, info.st_mtime_ns))
        except BaseException:
            dst.close()
            target.unlink()
            raise


def move_without_overwrite(source: Path, target: Path) -> None:
    """Move sem nunca substituir: levanta FileExistsError se o alvo já existir.

    A criação do alvo é atômica (hard link ou abertura exclusiva), então um arquivo que surja
    no destino depois da checagem de colisão também é preservado.
    """
    try:
        os.link(source, target, follow_symlinks=False)
    except FileExistsError:
        raise
    except OSError:
        # Outro sistema de arquivos ou sem suporte a hard links (ex.: exFAT): copia.
        _copy_exclusive(source, target)
    source.unlink()


def move_to_free_path(source: Path, target: Path) -> Path:
    for candidate in _candidate_paths(target):
        try:
            move_without_overwrite(source, candidate)
        except FileExistsError:
            continue
        return candidate
    raise AssertionError("unreachable")


class _NoFollowFileHandler(logging.FileHandler):
    """FileHandler que recusa abrir o log através de um link simbólico."""

    def _open(self) -> io.TextIOWrapper:
        flags = os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW
        return open(os.open(self.baseFilename, flags, 0o644), "a", encoding=self.encoding)


def configure_log(destination: Path) -> logging.Logger:
    log_path = destination / "sortsafe.log"
    logger = logging.getLogger(f"sortsafe.{destination}")
    logger.setLevel(logging.INFO)
    logger.propagate = False
    close_log(logger)
    try:
        handler = _NoFollowFileHandler(log_path, encoding="utf-8")
    except OSError as exc:
        if log_path.is_symlink():
            raise OrganizerError(
                f"Por segurança, o log não pode ser link simbólico: {log_path}"
            ) from exc
        raise
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    logger.addHandler(handler)
    return logger


def close_log(logger: logging.Logger) -> None:
    """Fecha e remove os handlers, para não duplicá-los entre chamadas no mesmo processo."""
    for handler in logger.handlers[:]:
        handler.close()
        logger.removeHandler(handler)


def printable(path: Path) -> str:
    """Escapa caracteres de controle (ex.: quebra de linha) para não forjar linhas no log."""
    return "".join(c if c.isprintable() else repr(c)[1:-1] for c in str(path))


def organize(options: OrganizerOptions, *, progress: bool = True) -> RunSummary:
    """Organiza arquivos diretamente dentro da origem; subpastas e ocultos não são percorridos."""
    # Import local: history importa de core.
    from sortsafe.history import RunRecorder
    from sortsafe.rules import find_rules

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
    files = sorted(
        (p for p in source.iterdir() if p.is_file() and not p.name.startswith(".")),
        key=lambda p: p.name.casefold(),
    )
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
            if progress:
                show_progress(index, total)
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


def show_progress(current: int, total: int, width: int = 30) -> None:
    fraction = current / total if total else 1.0
    filled = int(width * fraction)
    print(f"\r[{('#' * filled) + ('-' * (width - filled))}] {current}/{total}", end="", flush=True)
    if current == total:
        print()

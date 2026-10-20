"""Formato e validação dos registros de execução (JSON Lines), sem acesso a disco."""

import json
import posixpath
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import cast

from sortsafe.domain.categories import Mode
from sortsafe.domain.errors import OrganizerError

VERSION = 1
RUN_ID_PATTERN = re.compile(r"\d{8}-\d{6}-[0-9a-f]{6}")


@dataclass(frozen=True)
class RunRecord:
    path: Path
    run_id: str
    source: Path
    destination: Path
    moves: list[tuple[Path, Path]]
    created_dirs: list[Path]


def new_run_id(now: datetime) -> str:
    """Identificador ordenável pelo tempo: AAAAMMDD-HHMMSS-<microssegundos em 6 hex>, em UTC.

    UTC mantém a ordem após horário de verão ou troca de fuso; os microssegundos (e não um
    sufixo aleatório) a mantêm com duas execuções no mesmo segundo.
    """
    now = now.astimezone(UTC)
    return f"{now:%Y%m%d-%H%M%S}-{now.microsecond:06x}"


def header_entry(
    run_id: str, started: datetime, source: Path, destination: Path, mode: Mode
) -> dict[str, object]:
    return {
        "tipo": "execucao",
        "versao": VERSION,
        "id": run_id,
        "inicio": started.isoformat(timespec="seconds"),
        "origem": str(source),
        "destino": str(destination),
        "modo": str(mode),
    }


def dir_entry(path: Path) -> dict[str, object]:
    return {"tipo": "pasta", "caminho": str(path)}


def move_entry(source: Path, target: Path) -> dict[str, object]:
    return {"tipo": "movido", "de": str(source), "para": str(target)}


def undone_entry(at: datetime, *, returned: int, not_found: int, failed: int) -> dict[str, object]:
    return {
        "tipo": "desfeita",
        "em": at.isoformat(timespec="seconds"),
        "devolvidos": returned,
        "nao_encontrados": not_found,
        "falhas": failed,
    }


def refuse(path: Path, reason: str) -> OrganizerError:
    return OrganizerError(f"Registro recusado ({path}): {reason}.")


def parse_lines(path: Path, data: bytes) -> list[dict[str, object]]:
    entries: list[dict[str, object]] = []
    # O último pedaço não termina em quebra de linha: é uma linha incompleta (queda de energia,
    # disco cheio) ou vazio. Ignorá-lo mantém desfazível o que foi registrado antes.
    lines = data.split(b"\n")[:-1]
    try:
        for raw in lines:
            if not raw.strip(b"\0 \t\r"):
                continue
            entry: object = json.loads(raw.decode("utf-8"))
            if not isinstance(entry, dict):
                raise ValueError("linha não é um objeto")
            entries.append(cast(dict[str, object], entry))
    except ValueError as exc:
        raise refuse(path, f"conteúdo malformado ({exc})") from exc
    return entries


def is_undone(entries: list[dict[str, object]]) -> bool:
    return any(entry.get("tipo") == "desfeita" for entry in entries)


def _path_in(path: Path, entry: dict[str, object], key: str) -> Path:
    """Lê um caminho absoluto e normalizado, sem componentes '..'."""
    value = entry.get(key)
    if (
        not isinstance(value, str)
        or not posixpath.isabs(value)
        or posixpath.normpath(value) != value
        or ".." in Path(value).parts
    ):
        raise refuse(path, f"caminho inválido em '{key}'")
    return Path(value)


def _has_hidden_part(path: Path, destination: Path) -> bool:
    """Nada que a organização cria no destino tem parte oculta (ex.: `.sortsafe/`)."""
    return any(part.startswith(".") for part in path.relative_to(destination).parts)


def _parse_move(
    path: Path, entry: dict[str, object], source: Path, destination: Path
) -> tuple[Path, Path]:
    original, current = _path_in(path, entry, "de"), _path_in(path, entry, "para")
    if original.parent != source:
        raise refuse(path, f"'de' fora da origem: {original}")
    # A organização ignora ocultos, então uma linha com `de` oculto só pode ter sido
    # forjada (ex.: para plantar um ~/.zshrc quando a origem é a pasta pessoal).
    if original.name.startswith("."):
        raise refuse(path, f"'de' é um arquivo oculto: {original}")
    if destination not in current.parents:
        raise refuse(path, f"'para' fora do destino: {current}")
    if _has_hidden_part(current, destination):
        raise refuse(path, f"'para' com parte oculta: {current}")
    return original, current


def _parse_dir(path: Path, entry: dict[str, object], destination: Path) -> Path:
    folder = _path_in(path, entry, "caminho")
    if destination not in folder.parents:
        raise refuse(path, f"pasta fora do destino: {folder}")
    if _has_hidden_part(folder, destination):
        raise refuse(path, f"pasta com parte oculta: {folder}")
    return folder


def parse_record(path: Path, entries: list[dict[str, object]], destination: Path) -> RunRecord:
    """Valida as linhas de um registro; a checagem do índice local fica com quem lê o disco."""
    if not entries:
        raise refuse(path, "registro vazio")
    header = entries[0]
    if header.get("tipo") != "execucao" or header.get("versao") != VERSION:
        raise refuse(path, "cabeçalho ausente ou versão desconhecida")
    if header.get("destino") != str(destination):
        raise refuse(path, "o registro pertence a outro destino")
    run_id = header.get("id")
    if not isinstance(run_id, str) or not RUN_ID_PATTERN.fullmatch(run_id) or run_id != path.stem:
        raise refuse(path, "identificador inválido")
    source = _path_in(path, header, "origem")
    moves: list[tuple[Path, Path]] = []
    created_dirs: list[Path] = []
    # A comparação é léxica (sem resolve(), que seguiria links), e os caminhos já estão
    # normalizados por _path_in.
    for entry in entries[1:]:
        kind = entry.get("tipo")
        if kind == "movido":
            moves.append(_parse_move(path, entry, source, destination))
        elif kind == "pasta":
            created_dirs.append(_parse_dir(path, entry, destination))
        elif kind != "desfeita":
            raise refuse(path, f"tipo de linha desconhecido: {kind!r}")
    return RunRecord(path, run_id, source, destination, moves, created_dirs)

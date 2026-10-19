"""Registro estruturado de cada execução, usado pelo desfazer."""

from __future__ import annotations

import io
import json
import os
import stat
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, cast

from sortsafe.core import OrganizerError

if TYPE_CHECKING:
    from sortsafe.core import Mode

RECORDS_DIR = Path(".sortsafe") / "execucoes"
VERSION = 1


def new_run_id(now: datetime) -> str:
    """Identificador ordenável pelo tempo: AAAAMMDD-HHMMSS-<microssegundos em 6 hex>.

    Os microssegundos (e não um sufixo aleatório) mantêm a ordem da pilha mesmo com duas
    execuções no mesmo segundo.
    """
    return f"{now:%Y%m%d-%H%M%S}-{now.microsecond:06x}"


def _make_private_dirs(destination: Path) -> Path:
    """Cria .sortsafe/execucoes com modo 0o700, recusando pastas que sejam link simbólico."""
    current = destination
    for part in RECORDS_DIR.parts:
        current = current / part
        try:
            os.mkdir(current, 0o700)
        except FileExistsError:
            pass
        if not stat.S_ISDIR(os.lstat(current).st_mode):
            raise NotADirectoryError(
                f"Por segurança, a pasta de registros não pode ser link simbólico: {current}"
            )
    return current


class RunRecorder:
    """Grava o registro JSON Lines de uma execução real, linha a linha.

    O arquivo só é criado no primeiro evento, para execuções sem nenhum arquivo movido não
    ocuparem um passo da pilha do desfazer.
    """

    def __init__(self, source: Path, destination: Path, mode: Mode) -> None:
        self._source = source
        self._destination = destination
        self._mode = mode
        self._file: io.TextIOWrapper | None = None

    def open(self) -> None:
        """Cria o registro e grava o cabeçalho, se ainda não foi criado."""
        if self._file is not None:
            return
        folder = _make_private_dirs(self._destination)
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
        while True:
            now = datetime.now().astimezone()
            run_id = new_run_id(now)
            try:
                fd = os.open(folder / f"{run_id}.jsonl", flags, 0o600)
            except FileExistsError:
                continue  # Mesmo microssegundo de outra execução: tenta de novo.
            break
        self._file = open(fd, "w", encoding="utf-8")
        self._write(
            {
                "tipo": "execucao",
                "versao": VERSION,
                "id": run_id,
                "inicio": now.isoformat(timespec="seconds"),
                "origem": str(self._source),
                "destino": str(self._destination),
                "modo": str(self._mode),
            }
        )

    def record_dir(self, path: Path) -> None:
        self.open()
        self._write({"tipo": "pasta", "caminho": str(path)})

    def record_move(self, source: Path, target: Path) -> None:
        self.open()
        self._write({"tipo": "movido", "de": str(source), "para": str(target)})

    def close(self) -> None:
        if self._file is not None:
            self._file.close()
            self._file = None

    def _write(self, entry: dict[str, object]) -> None:
        assert self._file is not None
        # ensure_ascii (padrão) escapa também os surrogates de nomes que não são UTF-8.
        self._file.write(json.dumps(entry) + "\n")
        self._file.flush()


@dataclass(frozen=True)
class RunRecord:
    path: Path
    run_id: str
    source: Path
    destination: Path
    moves: list[tuple[Path, Path]]
    created_dirs: list[Path]


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _refuse(path: Path, reason: str) -> OrganizerError:
    return OrganizerError(f"Registro recusado ({path}): {reason}.")


def _check_private(path: Path, info: os.stat_result) -> None:
    """Só aceita registros do usuário atual que outros usuários não possam alterar."""
    if stat.S_ISLNK(info.st_mode):
        raise _refuse(path, "é link simbólico")
    if info.st_uid != os.getuid():
        raise _refuse(path, "pertence a outro usuário")
    if info.st_mode & 0o022:
        raise _refuse(path, "permissões abertas a outros usuários")


def _read_entries(path: Path) -> list[dict[str, object]]:
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    except OSError as exc:
        if path.is_symlink():
            raise _refuse(path, "é link simbólico") from exc
        raise
    with open(fd, "rb") as file:
        _check_private(path, os.fstat(file.fileno()))
        data = file.read()
    entries: list[dict[str, object]] = []
    try:
        for line in data.decode("utf-8").split("\n"):
            if not line:
                continue
            entry: object = json.loads(line)
            if not isinstance(entry, dict):
                raise ValueError("linha não é um objeto")
            entries.append(cast(dict[str, object], entry))
    except ValueError as exc:
        raise _refuse(path, f"conteúdo malformado ({exc})") from exc
    return entries


def _path_in(path: Path, entry: dict[str, object], key: str) -> Path:
    """Lê um caminho absoluto e normalizado, sem componentes '..'."""
    value = entry.get(key)
    if (
        not isinstance(value, str)
        or not os.path.isabs(value)
        or os.path.normpath(value) != value
        or ".." in Path(value).parts
    ):
        raise _refuse(path, f"caminho inválido em '{key}'")
    return Path(value)


def _parse(path: Path, entries: list[dict[str, object]], destination: Path) -> RunRecord:
    if not entries:
        raise _refuse(path, "registro vazio")
    header = entries[0]
    if header.get("tipo") != "execucao" or header.get("versao") != VERSION:
        raise _refuse(path, "cabeçalho ausente ou versão desconhecida")
    if header.get("destino") != str(destination):
        raise _refuse(path, "o registro pertence a outro destino")
    run_id = header.get("id")
    if not isinstance(run_id, str):
        raise _refuse(path, "identificador inválido")
    source = _path_in(path, header, "origem")
    moves: list[tuple[Path, Path]] = []
    created_dirs: list[Path] = []
    # A comparação é léxica (sem resolve(), que seguiria links), e os caminhos já estão
    # normalizados por _path_in.
    for entry in entries[1:]:
        kind = entry.get("tipo")
        if kind == "movido":
            original, current = _path_in(path, entry, "de"), _path_in(path, entry, "para")
            if original.parent != source:
                raise _refuse(path, f"'de' fora da origem: {original}")
            if destination not in current.parents:
                raise _refuse(path, f"'para' fora do destino: {current}")
            moves.append((original, current))
        elif kind == "pasta":
            folder = _path_in(path, entry, "caminho")
            if destination not in folder.parents:
                raise _refuse(path, f"pasta fora do destino: {folder}")
            created_dirs.append(folder)
        elif kind != "desfeita":
            raise _refuse(path, f"tipo de linha desconhecido: {kind!r}")
    return RunRecord(path, run_id, source, destination, moves, created_dirs)


def load_pending_run(destination: Path) -> RunRecord | None:
    """Devolve a execução mais recente ainda não desfeita, já validada.

    `destination` deve estar resolvido. Um registro pendente inválido levanta OrganizerError
    em vez de ser pulado, para o desfazer nunca "pular" uma execução sem o usuário saber.
    """
    folder = destination
    for part in RECORDS_DIR.parts:
        folder = folder / part
        if not os.path.lexists(folder):
            return None
        info = os.lstat(folder)
        _check_private(folder, info)
        if not stat.S_ISDIR(info.st_mode):
            raise _refuse(folder, "não é uma pasta")
    for path in sorted(folder.glob("*.jsonl"), reverse=True):
        entries = _read_entries(path)
        if any(entry.get("tipo") == "desfeita" for entry in entries):
            continue
        return _parse(path, entries, destination)
    return None


def mark_undone(record: RunRecord, *, returned: int, not_found: int, failed: int) -> None:
    """Acrescenta a linha 'desfeita', que faz o próximo desfazer ir à execução anterior."""
    entry = {
        "tipo": "desfeita",
        "em": _now(),
        "devolvidos": returned,
        "nao_encontrados": not_found,
        "falhas": failed,
    }
    fd = os.open(record.path, os.O_WRONLY | os.O_APPEND | os.O_NOFOLLOW)
    with open(fd, "w", encoding="utf-8") as file:
        file.write(json.dumps(entry) + "\n")

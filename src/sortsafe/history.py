"""Registro estruturado de cada execução, usado pelo desfazer."""

from __future__ import annotations

import io
import json
import os
import secrets
import stat
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from sortsafe.core import Mode

RECORDS_DIR = Path(".sortsafe") / "execucoes"
VERSION = 1


def new_run_id(now: datetime) -> str:
    """Identificador ordenável pelo tempo: AAAAMMDD-HHMMSS-<6 hex aleatórios>."""
    return f"{now:%Y%m%d-%H%M%S}-{secrets.token_hex(3)}"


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
        now = datetime.now().astimezone()
        run_id = new_run_id(now)
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
        fd = os.open(folder / f"{run_id}.jsonl", flags, 0o600)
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

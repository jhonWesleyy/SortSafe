"""Log persistente do destino (`sortsafe.log`)."""

import io
import logging
import os
from pathlib import Path

from sortsafe.domain.errors import OrganizerError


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

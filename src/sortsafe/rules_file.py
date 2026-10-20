"""Regras personalizadas (`sortsafe.toml`): leitura do arquivo; a validação fica no domínio."""

import errno
import os
import stat
import tomllib
from pathlib import Path

from sortsafe.domain.errors import OrganizerError
from sortsafe.domain.rules import Rules, parse_rules

RULES_FILE = "sortsafe.toml"
MAX_RULES_SIZE = 1024 * 1024


def _unreadable(path: Path, exc: OSError) -> OrganizerError:
    return OrganizerError(f"Não foi possível ler o arquivo de regras {path}: {exc.strerror or exc}")


def load_rules(path: Path, *, follow_symlinks: bool) -> Rules:
    """Lê e valida um arquivo de regras; sem `follow_symlinks`, recusa link simbólico."""
    flags = os.O_RDONLY | os.O_NONBLOCK | (0 if follow_symlinks else os.O_NOFOLLOW)
    try:
        fd = os.open(path, flags)
    except FileNotFoundError:
        raise OrganizerError(f"Arquivo de regras não encontrado: {path}") from None
    except OSError as exc:
        # Sem seguir links, ELOOP quer dizer que o próprio arquivo é um link; seguindo, é ciclo.
        if exc.errno == errno.ELOOP and not follow_symlinks:
            raise OrganizerError(f"O arquivo de regras é um link simbólico: {path}") from None
        raise _unreadable(path, exc) from None
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise OrganizerError(f"O arquivo de regras não é um arquivo comum: {path}")
        with os.fdopen(os.dup(fd), "rb") as file:
            raw = file.read(MAX_RULES_SIZE + 1)
    except OSError as exc:
        raise _unreadable(path, exc) from None
    finally:
        os.close(fd)
    if len(raw) > MAX_RULES_SIZE:
        raise OrganizerError(f"O arquivo de regras é maior que 1 MiB: {path}")
    try:
        data = tomllib.loads(raw.decode("utf-8"))
    except UnicodeDecodeError:
        raise OrganizerError(f"Regras inválidas em {path}: o arquivo não é UTF-8") from None
    except tomllib.TOMLDecodeError as exc:
        raise OrganizerError(f"Regras inválidas em {path}: {exc}") from None
    except RecursionError:
        raise OrganizerError(f"Regras inválidas em {path}: aninhamento profundo demais") from None
    return parse_rules(data, path)


def find_rules(destination: Path, explicit: Path | None) -> Rules | None:
    """Regras de `explicit`, senão de `<destino>/sortsafe.toml` (sem seguir link), senão nenhuma."""
    if explicit is not None:
        return load_rules(explicit.expanduser().resolve(), follow_symlinks=True)
    candidate = destination / RULES_FILE
    # lstat em vez de lexists: um destino que não pode ser lido não pode esconder as regras.
    try:
        os.lstat(candidate)
    except FileNotFoundError, NotADirectoryError:
        # Destino ainda inexistente, ou sob um arquivo: aí não há regras, e o erro real (se
        # houver) aparece ao criar o destino.
        return None
    except OSError as exc:
        raise _unreadable(candidate, exc) from None
    return load_rules(candidate, follow_symlinks=False)

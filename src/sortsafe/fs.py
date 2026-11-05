"""Operações de disco com as proteções do SortSafe: nada sobrescreve, nada segue link simbólico."""

import contextlib
import os
import shutil
import stat
from dataclasses import dataclass
from pathlib import Path

from sortsafe.domain.planning import candidate_paths


@dataclass(frozen=True)
class SourceListing:
    """Arquivos a organizar e links ignorados (caminho, motivo), ambos em ordem `casefold`."""

    files: list[Path]
    ignored: list[tuple[Path, str]]


def _ignored_link_reason(path: Path) -> str | None:
    """Motivo para ignorar um link da origem que não aponta para arquivo, ou `None`."""
    if not path.is_symlink():
        return None
    if not path.exists():
        return "link quebrado"
    return "link para pasta" if path.is_dir() else None


def list_source_files(source: Path) -> SourceListing:
    """Entradas não ocultas diretamente na origem; subpastas não entram.

    Links para arquivos entram (são movidos como links). Links quebrados e links para pastas
    ficam de fora, mas são devolvidos em `ignored` para o log registrar.
    """
    files: list[Path] = []
    ignored: list[tuple[Path, str]] = []
    for path in sorted(source.iterdir(), key=lambda p: p.name.casefold()):
        if path.name.startswith("."):
            continue
        if reason := _ignored_link_reason(path):
            ignored.append((path, reason))
        elif path.is_file():
            files.append(path)
    return SourceListing(files, ignored)


def collision_safe_path(path: Path, reserved: set[Path]) -> Path:
    return next(
        candidate
        for candidate in candidate_paths(path)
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


def check_real_dirs(destination: Path, folder: Path) -> None:
    """Exige que toda pasta entre o destino e `folder` seja pasta real, sem criar nada."""
    current = destination
    for part in folder.relative_to(destination).parts:
        current = current / part
        if not stat.S_ISDIR(os.lstat(current).st_mode):
            raise NotADirectoryError(
                f"Por segurança, a pasta de destino não pode ser link simbólico: {current}"
            )


def is_same_entry(destination: Path, item: Path, target: Path) -> bool:
    """Diz se o alvo é o próprio arquivo, inclusive em discos que ignoram maiúsculas.

    Num disco que não diferencia maiúsculas (padrão do macOS), `D/imagens/foto.jpg` e
    `D/Imagens/foto.jpg` são o mesmo arquivo. Por isso compara a pasta pela identidade no
    disco, com `lstat` e exigindo pastas reais abaixo do destino, para um link não contar.
    """
    if target == item:
        return True
    if target.name != item.name:
        return False
    try:
        check_real_dirs(destination, target.parent)
        return os.path.samestat(os.lstat(target.parent), os.lstat(item.parent))
    except OSError:
        return False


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
    no destino depois da checagem de colisão também é preservado. Se a origem não puder ser
    removida, o alvo recém-criado é apagado e a exceção original sai: o arquivo fica só na origem.
    """
    try:
        os.link(source, target, follow_symlinks=False)
    except FileExistsError:
        raise
    except OSError:
        # Outro sistema de arquivos ou sem suporte a hard links (ex.: exFAT): copia.
        _copy_exclusive(source, target)
    try:
        source.unlink()
    except OSError:
        # Só OSError: ele garante que a origem continua lá. Com BaseException, um Ctrl+C logo
        # depois de um unlink bem-sucedido apagaria o único exemplar. A origem nunca é tocada.
        with contextlib.suppress(OSError):
            target.unlink()
        raise


def move_to_free_path(source: Path, target: Path) -> Path:
    for candidate in candidate_paths(target):
        try:
            move_without_overwrite(source, candidate)
        except FileExistsError:
            continue
        return candidate
    raise AssertionError("unreachable")

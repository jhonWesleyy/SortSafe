"""Registro estruturado de cada execução, usado pelo desfazer."""

import errno
import json
import os
import stat
from datetime import datetime
from pathlib import Path

from sortsafe.domain.categories import Mode
from sortsafe.domain.records import (
    RUN_ID_PATTERN,
    RunRecord,
    dir_entry,
    header_entry,
    is_undone,
    move_entry,
    new_run_id,
    parse_lines,
    parse_record,
    refuse,
    undone_entry,
)

RECORDS_DIR = Path(".sortsafe") / "execucoes"
INDEX_DIR = Path("sortsafe") / "execucoes"


def index_dir() -> Path:
    """Pasta do índice de execuções, fora do destino: $XDG_STATE_HOME/sortsafe/execucoes.

    O índice prova que um registro foi criado por este usuário nesta máquina; sem ele, um
    registro forjado num disco externo que ignora donos passaria nas checagens de permissão.
    """
    state = os.environ.get("XDG_STATE_HOME", "")
    if not os.path.isabs(state):
        state = str(Path.home() / ".local" / "state")  # A especificação XDG manda ignorar.
    return Path(state) / INDEX_DIR


def _make_private_dirs(base: Path, relative: Path) -> Path:
    """Cria `relative` dentro de `base` com modo 0o700, recusando pastas que sejam links."""
    current = base
    for part in relative.parts:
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

    O arquivo só é criado no primeiro evento e é removido ao fechar se nenhum arquivo foi
    movido, para essas execuções não ocuparem um passo da pilha do desfazer. Depois de uma
    falha de gravação o registro deixa de aceitar eventos, e `open` passa a falhar: nenhum
    arquivo é movido sem registro.
    """

    def __init__(self, source: Path, destination: Path, mode: Mode) -> None:
        self._source = source
        self._destination = destination
        self._mode = mode
        self._fd: int | None = None
        self._paths: list[Path] = []
        self._moved = False
        self._broken = False

    def open(self) -> None:
        """Cria o registro e grava o cabeçalho, se ainda não foi criado."""
        if self._broken:
            raise OSError(errno.EIO, "histórico indisponível após falha de gravação")
        if self._fd is not None:
            return
        folder = _make_private_dirs(self._destination, RECORDS_DIR)
        index = index_dir()
        index.parent.parent.mkdir(parents=True, exist_ok=True)
        index = _make_private_dirs(index.parent.parent, INDEX_DIR)
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
        while True:
            now = datetime.now().astimezone()
            run_id = new_run_id(now)
            try:
                # O índice vem antes do registro: uma entrada sem registro é inofensiva, mas um
                # registro sem entrada bloquearia o desfazer.
                index_fd = os.open(index / f"{run_id}.json", flags, 0o600)
            except FileExistsError:
                continue  # Mesmo microssegundo de outra execução: tenta de novo.
            break
        self._paths.append(index / f"{run_id}.json")
        entry = {"id": run_id, "origem": str(self._source), "destino": str(self._destination)}
        with open(index_fd, "w", encoding="utf-8") as index_file:
            index_file.write(json.dumps(entry) + "\n")
        self._fd = os.open(folder / f"{run_id}.jsonl", flags, 0o600)
        self._paths.append(folder / f"{run_id}.jsonl")
        self._write(header_entry(run_id, now, self._source, self._destination, self._mode))

    def record_dir(self, path: Path) -> None:
        self.open()
        self._write(dir_entry(path))

    def record_move(self, source: Path, target: Path) -> None:
        self.open()
        self._write(move_entry(source, target))
        self._moved = True

    def close(self) -> None:
        if self._fd is not None:
            os.close(self._fd)
            self._fd = None
        if not self._moved:
            # Só arquivos criados por esta execução, sem nenhum arquivo movido registrado.
            for path in self._paths:
                try:
                    os.unlink(path)
                except FileNotFoundError:
                    pass
        self._paths = []

    def _write(self, entry: dict[str, object]) -> None:
        assert self._fd is not None
        # ensure_ascii (padrão) escapa também os surrogates de nomes que não são UTF-8, então
        # a linha é ASCII puro e vai inteira num único write.
        data = (json.dumps(entry) + "\n").encode("ascii")
        try:
            if os.write(self._fd, data) != len(data):
                raise OSError(errno.ENOSPC, "gravação incompleta do histórico")
        except OSError:
            self._broken = True
            raise


def _check_private(path: Path, info: os.stat_result) -> None:
    """Só aceita registros do usuário atual que outros usuários não possam alterar."""
    if stat.S_ISLNK(info.st_mode):
        raise refuse(path, "é link simbólico")
    if info.st_uid != os.getuid():
        raise refuse(path, "pertence a outro usuário")
    if info.st_mode & 0o022:
        raise refuse(path, "permissões abertas a outros usuários")


def _read_entries(path: Path) -> list[dict[str, object]]:
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    except OSError as exc:
        if path.is_symlink():
            raise refuse(path, "é link simbólico") from exc
        raise
    with open(fd, "rb") as file:
        _check_private(path, os.fstat(file.fileno()))
        data = file.read()
    return parse_lines(path, data)


def _parse(path: Path, entries: list[dict[str, object]], destination: Path) -> RunRecord:
    record = parse_record(path, entries, destination)
    _check_index(path, record.run_id, record.source, destination)
    return record


def _check_index(path: Path, run_id: str, source: Path, destination: Path) -> None:
    """Exige uma entrada no índice local com a mesma origem e o mesmo destino."""
    index = index_dir()
    try:
        for folder in (index.parent, index):
            info = os.lstat(folder)
            _check_private(folder, info)
            if not stat.S_ISDIR(info.st_mode):
                raise refuse(folder, "não é uma pasta")
        entries = _read_entries(index / f"{run_id}.json")
    except FileNotFoundError as exc:
        raise refuse(path, "a execução não consta no índice deste usuário") from exc
    expected = {"id": run_id, "origem": str(source), "destino": str(destination)}
    if entries != [expected]:
        raise refuse(path, "o registro não confere com o índice deste usuário")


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
            raise refuse(folder, "não é uma pasta")
    # O filtro pelo formato do id ignora arquivos alheios, como os "._*" que o macOS cria em
    # discos exFAT/FAT/SMB.
    records = [path for path in folder.glob("*.jsonl") if RUN_ID_PATTERN.fullmatch(path.stem)]
    for path in sorted(records, reverse=True):
        entries = _read_entries(path)
        if is_undone(entries):
            continue
        return _parse(path, entries, destination)
    return None


def mark_undone(record: RunRecord, *, returned: int, not_found: int, failed: int) -> None:
    """Acrescenta a linha 'desfeita', que faz o próximo desfazer ir à execução anterior."""
    entry = undone_entry(
        datetime.now().astimezone(), returned=returned, not_found=not_found, failed=failed
    )
    fd = os.open(record.path, os.O_WRONLY | os.O_APPEND | os.O_NOFOLLOW)
    with open(fd, "w", encoding="utf-8") as file:
        file.write(json.dumps(entry) + "\n")
    # Sem a entrada, o registro não pode ser "reaberto" apagando a linha 'desfeita'.
    try:
        os.unlink(index_dir() / f"{record.run_id}.json")
    except FileNotFoundError:
        pass

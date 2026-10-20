"""Planejamento puro: pastas de destino e nomes candidatos, sem acesso a disco."""

from collections.abc import Iterator
from datetime import datetime
from pathlib import Path

from sortsafe.domain.categories import Mode, category_for
from sortsafe.domain.rules import Rules


def target_parts(name: str, mtime: float, mode: Mode, rules: Rules | None) -> tuple[str, ...]:
    """Pastas (relativas ao destino, sem o nome do arquivo) para o arquivo."""
    date = datetime.fromtimestamp(mtime)
    category = rules.folder_for(name) if rules else (category_for(name),)
    if mode is Mode.TYPE:
        return category
    if mode is Mode.DATE:
        return (str(date.year), f"{date.month:02d}")
    return (*category, str(date.year), f"{date.month:02d}")


def candidate_paths(path: Path) -> Iterator[Path]:
    yield path
    index = 1
    while True:
        yield path.with_name(f"{path.stem} ({index}){path.suffix}")
        index += 1

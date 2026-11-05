"""Modos de organização e categorias por extensão."""

from enum import StrEnum
from pathlib import Path


class Mode(StrEnum):
    TYPE = "tipo"
    DATE = "data"
    HYBRID = "hibrido"


EXTENSION_TYPES: dict[str, str] = {
    ".jpg": "Imagens",
    ".jpeg": "Imagens",
    ".png": "Imagens",
    ".gif": "Imagens",
    ".webp": "Imagens",
    ".bmp": "Imagens",
    ".svg": "Imagens",
    ".heic": "Imagens",
    ".heif": "Imagens",
    ".tif": "Imagens",
    ".tiff": "Imagens",
    ".pdf": "Documentos",
    ".doc": "Documentos",
    ".docx": "Documentos",
    ".odt": "Documentos",
    ".txt": "Documentos",
    ".rtf": "Documentos",
    ".md": "Documentos",
    ".epub": "Documentos",
    ".pages": "Documentos",
    ".xls": "Planilhas",
    ".xlsx": "Planilhas",
    ".csv": "Planilhas",
    ".ods": "Planilhas",
    ".numbers": "Planilhas",
    ".ppt": "Apresentacoes",
    ".pptx": "Apresentacoes",
    ".odp": "Apresentacoes",
    ".key": "Apresentacoes",
    ".mp4": "Videos",
    ".mkv": "Videos",
    ".mov": "Videos",
    ".avi": "Videos",
    ".webm": "Videos",
    ".m4v": "Videos",
    ".mp3": "Audio",
    ".wav": "Audio",
    ".flac": "Audio",
    ".m4a": "Audio",
    ".aac": "Audio",
    ".ogg": "Audio",
    ".opus": "Audio",
    ".zip": "Compactados",
    ".rar": "Compactados",
    ".7z": "Compactados",
    ".tar": "Compactados",
    ".gz": "Compactados",
    ".bz2": "Compactados",
    ".xz": "Compactados",
    ".tgz": "Compactados",
    ".dmg": "Instaladores",
    ".pkg": "Instaladores",
    ".exe": "Instaladores",
    ".msi": "Instaladores",
    ".deb": "Instaladores",
    ".rpm": "Instaladores",
    ".appimage": "Instaladores",
}

# Extensões com mais de um sufixo; são testadas antes do último sufixo (`.gz`, `.xz`...).
COMPOUND_EXTENSION_TYPES: dict[str, str] = {
    ".tar.gz": "Compactados",
    ".tar.bz2": "Compactados",
    ".tar.xz": "Compactados",
}

OTHER = "Outros"


def category_for(name: str) -> str:
    """Categoria pela extensão, sem diferenciar maiúsculas; compostas têm prioridade."""
    lowered = name.lower()
    for extension, category in COMPOUND_EXTENSION_TYPES.items():
        if lowered.endswith(extension) and len(lowered) > len(extension):
            return category
    return EXTENSION_TYPES.get(Path(name).suffix.lower(), OTHER)

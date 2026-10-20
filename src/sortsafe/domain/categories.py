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

OTHER = "Outros"


def category_for(name: str) -> str:
    return EXTENSION_TYPES.get(Path(name).suffix.lower(), OTHER)

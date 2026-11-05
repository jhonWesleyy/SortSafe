"""Regras personalizadas: validação do conteúdo e escolha da pasta de cada arquivo."""

import fnmatch
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from sortsafe.domain.categories import (
    COMPOUND_EXTENSION_TYPES,
    EXTENSION_TYPES,
    OTHER,
    Mode,
    category_for,
)
from sortsafe.domain.errors import OrganizerError

TOP_KEYS = {"versao", "modo", "pastas", "regras"}
RULE_KEYS = {"pasta", "nome", "extensoes"}
CATEGORIES = set(EXTENSION_TYPES.values()) | set(COMPOUND_EXTENSION_TYPES.values()) | {OTHER}


def _fold(text: str) -> str:
    # NFC antes do casefold: nomes vindos do macOS podem estar decompostos (NFD).
    return unicodedata.normalize("NFC", text).casefold()


@dataclass(frozen=True)
class Rule:
    folder: tuple[str, ...]
    names: tuple[str, ...]
    extensions: tuple[str, ...]

    def matches(self, name: str) -> bool:
        lowered = _fold(name)
        if self.names and not any(fnmatch.fnmatchcase(lowered, p) for p in self.names):
            return False
        return not self.extensions or any(
            lowered.endswith(ext) and len(lowered) > len(ext) for ext in self.extensions
        )


@dataclass(frozen=True)
class Rules:
    path: Path
    mode: Mode | None
    folders: dict[str, tuple[str, ...]]
    rules: tuple[Rule, ...]

    def folder_for(self, name: str) -> tuple[str, ...]:
        """Pasta (relativa ao destino) do arquivo: primeira regra que casar ou categoria."""
        for rule in self.rules:
            if rule.matches(name):
                return rule.folder
        category = category_for(name)
        return self.folders.get(category, (category,))


class _Invalid(Exception):
    def __init__(self, where: str, reason: str) -> None:
        super().__init__(f"{where}: {reason}")


def _folder(value: object, where: str, label: str) -> tuple[str, ...]:
    if not isinstance(value, str) or not value:
        raise _Invalid(where, f"{label}deve ser um texto não vazio")
    if value.startswith("/"):
        raise _Invalid(where, f"{label}deve ser relativa ao destino")
    if any(unicodedata.category(c) == "Cc" for c in value):
        raise _Invalid(where, f"{label}não pode conter caracteres de controle")
    parts = tuple(value.split("/"))
    for part in parts:
        if not part:
            raise _Invalid(where, f"{label}não pode ter partes vazias")
        if part == "..":
            raise _Invalid(where, f'{label}não pode conter ".."')
        if part.startswith("."):
            raise _Invalid(where, f'{label}não pode ter partes começando com "."')
    return parts


def _texts(value: object, where: str, key: str) -> tuple[str, ...]:
    items = cast(list[object], value) if isinstance(value, list) else [value]
    if not items:
        raise _Invalid(where, f'"{key}" não pode ser vazio')
    if not all(isinstance(item, str) and item for item in items):
        raise _Invalid(where, f'"{key}" deve ser um texto ou uma lista de textos não vazios')
    return tuple(_fold(cast(str, item)) for item in items)


def _rule(value: object, where: str) -> Rule:
    if not isinstance(value, dict):
        raise _Invalid(where, "deve ser uma tabela")
    data = cast(dict[str, object], value)
    for key in data:
        if key not in RULE_KEYS:
            raise _Invalid(where, f'chave desconhecida "{key}"')
    if "pasta" not in data:
        raise _Invalid(where, '"pasta" é obrigatória')
    folder = _folder(data["pasta"], where, '"pasta" ')
    if "nome" not in data and "extensoes" not in data:
        raise _Invalid(where, 'use "nome" e/ou "extensoes"')
    names = _texts(data["nome"], where, "nome") if "nome" in data else ()
    extensions = _texts(data["extensoes"], where, "extensoes") if "extensoes" in data else ()
    for ext in extensions:
        if not ext.startswith("."):
            raise _Invalid(where, 'extensão deve começar com "."')
        if len(ext) < 2 or "/" in ext:
            raise _Invalid(where, f'extensão inválida "{ext}"')
    return Rule(folder, names, extensions)


def _parse(data: dict[str, Any]) -> tuple[Mode | None, dict[str, tuple[str, ...]], list[Rule]]:
    for key in data:
        if key not in TOP_KEYS:
            raise _Invalid(key, "chave desconhecida")
    if "versao" not in data:
        raise _Invalid("versao", "obrigatória")
    version = data["versao"]
    if type(version) is not int or version != 1:
        raise _Invalid("versao", "só a versão 1 é aceita")
    mode = None
    if "modo" in data:
        if data["modo"] == Mode.DATE.value:
            # O modo data não usa categorias, então as regras do próprio arquivo não valeriam.
            raise _Invalid("modo", "use tipo ou hibrido (o modo data não usa regras)")
        if data["modo"] not in (Mode.TYPE.value, Mode.HYBRID.value):
            raise _Invalid("modo", "use tipo ou hibrido")
        mode = Mode(data["modo"])
    raw_folders = data.get("pastas", {})
    if not isinstance(raw_folders, dict):
        raise _Invalid("pastas", "deve ser uma tabela")
    folders: dict[str, tuple[str, ...]] = {}
    for category, folder in cast(dict[str, object], raw_folders).items():
        where = f"pastas.{category}"
        if category not in CATEGORIES:
            raise _Invalid(where, "categoria desconhecida")
        folders[category] = _folder(folder, where, "")
    raw_rules = data.get("regras", [])
    if not isinstance(raw_rules, list):
        raise _Invalid("regras", "deve ser uma lista de tabelas ([[regras]])")
    rules = [
        _rule(rule, f"regra {number}")
        for number, rule in enumerate(cast(list[object], raw_rules), start=1)
    ]
    return mode, folders, rules


def parse_rules(data: dict[str, Any], path: Path) -> Rules:
    """Valida o conteúdo já lido de um arquivo de regras; levanta `OrganizerError` se inválido."""
    try:
        mode, folders, rules = _parse(data)
    except _Invalid as exc:
        raise OrganizerError(f"Regras inválidas em {path}: {exc}") from None
    return Rules(path, mode, folders, tuple(rules))

"""Garante as camadas do pacote lendo o código-fonte com `ast`."""

import ast
from collections.abc import Iterator
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent / "src" / "sortsafe"
MAX_FUNCTION_LINES = 40
DOMAIN_FORBIDDEN = {"os", "shutil", "io", "logging", "tomllib", "stat"}


def parsed_modules(folder: Path = SRC) -> Iterator[tuple[Path, ast.Module]]:
    for path in sorted(folder.rglob("*.py")):
        yield path, ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def imported_names(tree: ast.AST) -> Iterator[str]:
    """Nomes de módulo importados, inclusive em blocos `if TYPE_CHECKING`."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from (alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            module = "." * node.level + (node.module or "")
            yield module
            # `from pacote import modulo` também importa `pacote.modulo`.
            separator = "" if module.endswith(".") else "."
            yield from (f"{module}{separator}{alias.name}" for alias in node.names)


def functions() -> Iterator[tuple[Path, ast.FunctionDef | ast.AsyncFunctionDef]]:
    for path, tree in parsed_modules():
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
                yield path, node


def is_forbidden(name: str, forbidden: set[str]) -> bool:
    """Import relativo (que esconderia o alvo) ou de um dos módulos proibidos ou de dentro dele."""
    return name.startswith(".") or any(
        name == module or name.startswith(f"{module}.") for module in forbidden
    )


# Entradas e casos de uso; o resto do nível superior é casca.
NOT_SHELL = {"organize", "undo", "cli", "__init__", "__main__"}
DYNAMIC_IMPORT_MODULES = {"importlib", "runpy", "pkgutil"}


def shell_modules() -> set[str]:
    """Módulos de nível superior que não são casos de uso, CLI nem pontos de entrada."""
    return {path.stem for path in SRC.glob("*.py") if path.stem not in NOT_SHELL}


def imports_of(module_names: set[str]) -> Iterator[tuple[str, str]]:
    """Pares (módulo, importado) para os módulos de nível superior pedidos."""
    for path, tree in parsed_modules(SRC):
        if path.parent == SRC and path.stem in module_names:
            for name in imported_names(tree):
                yield path.stem, name


def test_domain_is_pure() -> None:
    offenders: list[str] = []
    for path, tree in parsed_modules(SRC / "domain"):
        for name in imported_names(tree):
            root = name.split(".")[0]
            outside = name.startswith("sortsafe") and not (
                name == "sortsafe.domain" or name.startswith("sortsafe.domain.")
            )
            if root in DOMAIN_FORBIDDEN or outside or name.startswith("."):
                offenders.append(f"{path.name} importa {name}")
    assert not offenders, offenders


def test_shell_does_not_import_use_cases() -> None:
    forbidden = {"sortsafe.organize", "sortsafe.undo", "sortsafe.cli"}
    offenders = [
        f"{module} importa {name}"
        for module, name in imports_of(shell_modules())
        if is_forbidden(name, forbidden)
    ]
    assert not offenders, offenders


def test_use_cases_do_not_import_cli() -> None:
    offenders = [
        f"{module} importa {name}"
        for module, name in imports_of({"organize", "undo"})
        if is_forbidden(name, {"sortsafe.cli"})
    ]
    assert not offenders, offenders


def test_no_imports_inside_functions() -> None:
    offenders = [
        f"{path.name}:{inner.lineno} em {func.name}"
        for path, func in functions()
        for inner in ast.walk(func)
        if isinstance(inner, ast.Import | ast.ImportFrom)
    ]
    assert not offenders, offenders


def test_functions_are_short() -> None:
    offenders = [
        f"{path.name}:{func.name} tem {length} linhas"
        for path, func in functions()
        if (length := (func.end_lineno or func.lineno) - func.lineno + 1) > MAX_FUNCTION_LINES
    ]
    assert not offenders, offenders


def test_checker_sees_names_imported_from_a_package() -> None:
    # `from sortsafe import organize` importa o módulo organize, não só o pacote.
    names = set(imported_names(ast.parse("from sortsafe import organize")))
    assert "sortsafe.organize" in names


def test_checker_flags_relative_imports_in_shell() -> None:
    assert is_forbidden(".organize", {"sortsafe.organize"})
    assert is_forbidden("sortsafe.organize.organize", {"sortsafe.organize"})
    assert not is_forbidden("sortsafe.domain.records", {"sortsafe.organize"})


def test_shell_modules_are_discovered() -> None:
    # Falha de propósito quando surge um módulo novo no nível superior: ele entra nas regras da
    # casca automaticamente, e este teste obriga a confirmar que é isso mesmo.
    assert shell_modules() == {"fs", "log", "history", "rules_file"}


def test_no_star_or_dynamic_imports() -> None:
    # `import *` e imports dinâmicos escondem do teste o que está sendo importado.
    offenders: list[str] = []
    for path, tree in parsed_modules():
        for node in ast.walk(tree):
            match node:
                case ast.ImportFrom(names=names) if any(a.name == "*" for a in names):
                    offenders.append(f"{path.name}:{node.lineno} usa import *")
                case ast.ImportFrom(module=module) if (module or "").split(".")[
                    0
                ] in DYNAMIC_IMPORT_MODULES:
                    offenders.append(f"{path.name}:{node.lineno} importa {module}")
                case ast.Import(names=names):
                    offenders.extend(
                        f"{path.name}:{node.lineno} importa {a.name}"
                        for a in names
                        if a.name.split(".")[0] in DYNAMIC_IMPORT_MODULES
                    )
                case ast.Name(id="__import__") | ast.Attribute(attr="__import__"):
                    offenders.append(f"{path.name}:{node.lineno} usa __import__")
                case ast.Constant(value="__import__"):
                    offenders.append(f"{path.name}:{node.lineno} cita __import__")
                case _:
                    pass
    assert not offenders, offenders

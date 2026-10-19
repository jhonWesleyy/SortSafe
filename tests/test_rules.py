import os
import unicodedata
from pathlib import Path
from typing import Any

import pytest

from sortsafe.core import Mode, OrganizerError
from sortsafe.rules import MAX_RULES_SIZE, find_rules, load_rules, parse_rules

RULES_PATH = Path("/x/sortsafe.toml")
PREFIX = "Regras inválidas em /x/sortsafe.toml: "


def _rules(*rules: dict[str, Any], **top: Any) -> dict[str, Any]:
    return {"versao": 1, "regras": list(rules), **top}


def test_first_matching_rule_wins() -> None:
    rules = parse_rules(
        _rules({"pasta": "A", "nome": "*fatura*"}, {"pasta": "B", "extensoes": ".pdf"}),
        RULES_PATH,
    )
    assert rules.folder_for("Fatura-maio.PDF") == ("A",)
    assert rules.folder_for("x.pdf") == ("B",)


def test_name_and_extension_must_both_match() -> None:
    rule = {"pasta": "F", "nome": ["*fatura*", "*boleto*"], "extensoes": [".pdf"]}
    rules = parse_rules(_rules(rule), RULES_PATH)
    assert rules.folder_for("boleto.pdf") == ("F",)
    assert rules.folder_for("boleto.txt") == ("Documentos",)


def test_compound_extension_ignores_case() -> None:
    rules = parse_rules(_rules({"pasta": "C", "extensoes": ".tar.gz"}), RULES_PATH)
    assert rules.folder_for("Backup.TAR.GZ") == ("C",)
    assert rules.folder_for(".tar.gz") == ("Outros",)


def test_builtin_category_can_be_renamed() -> None:
    data = {"versao": 1, "pastas": {"Imagens": "20-29 Mídia/21 Imagens", "Outros": "90 Outros"}}
    rules = parse_rules(data, RULES_PATH)
    assert rules.folder_for("foto.png") == ("20-29 Mídia", "21 Imagens")
    assert rules.folder_for("x.xyz") == ("90 Outros",)
    assert rules.folder_for("a.txt") == ("Documentos",)


def test_mode_is_optional() -> None:
    assert parse_rules({"versao": 1}, RULES_PATH).mode is None
    assert parse_rules({"versao": 1, "modo": "tipo"}, RULES_PATH).mode is Mode.TYPE


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        ({}, "versao: obrigatória"),
        ({"versao": 2}, "versao: só a versão 1 é aceita"),
        ({"versao": 1, "cor": "azul"}, "cor: chave desconhecida"),
        ({"versao": 1, "modo": "x"}, "modo: use tipo, data ou hibrido"),
        ({"versao": 1, "pastas": {"Fotos": "A"}}, "pastas.Fotos: categoria desconhecida"),
        (_rules({"nome": "*a*"}), 'regra 1: "pasta" é obrigatória'),
        (_rules({"pasta": "A"}), 'regra 1: use "nome" e/ou "extensoes"'),
        (_rules({"pasta": "A", "nome": "a", "dono": "x"}), 'regra 1: chave desconhecida "dono"'),
        (_rules({"pasta": "A", "extensoes": "pdf"}), 'regra 1: extensão deve começar com "."'),
        (_rules({"pasta": "A", "nome": []}), 'regra 1: "nome" não pode ser vazio'),
    ],
)
def test_invalid_rules_are_rejected(data: dict[str, Any], expected: str) -> None:
    with pytest.raises(OrganizerError) as error:
        parse_rules(data, RULES_PATH)
    assert str(error.value) == PREFIX + expected


@pytest.mark.parametrize(
    "folder", ["/abs", "a//b", "a/", "a/../b", "./a", ".sortsafe", "a/.oculta", "a\nb", ""]
)
def test_unsafe_folders_are_rejected(folder: str) -> None:
    with pytest.raises(OrganizerError) as error:
        parse_rules(_rules({"pasta": folder, "nome": "*"}), RULES_PATH)
    assert str(error.value).startswith(PREFIX + 'regra 1: "pasta" ')


def test_unsafe_renamed_category_is_rejected() -> None:
    with pytest.raises(OrganizerError) as error:
        parse_rules({"versao": 1, "pastas": {"Imagens": "../fora"}}, RULES_PATH)
    assert str(error.value).startswith(PREFIX + "pastas.Imagens: ")


def test_boolean_version_is_rejected() -> None:
    with pytest.raises(OrganizerError) as error:
        parse_rules({"versao": True}, RULES_PATH)
    assert str(error.value) == PREFIX + "versao: só a versão 1 é aceita"


def test_find_rules_uses_destination_file(tmp_path: Path) -> None:
    (tmp_path / "sortsafe.toml").write_text("versao = 1\n")
    rules = find_rules(tmp_path, None)
    assert rules is not None
    assert rules.path == tmp_path / "sortsafe.toml"


def test_find_rules_without_file_returns_none(tmp_path: Path) -> None:
    assert find_rules(tmp_path, None) is None


def test_explicit_rules_win_over_destination(tmp_path: Path) -> None:
    (tmp_path / "sortsafe.toml").write_text('versao = 1\nmodo = "data"\n')
    explicit = tmp_path / "outras.toml"
    explicit.write_text('versao = 1\nmodo = "tipo"\n')
    rules = find_rules(tmp_path, explicit)
    assert rules is not None
    assert rules.mode is Mode.TYPE


def test_missing_explicit_rules_are_rejected(tmp_path: Path) -> None:
    with pytest.raises(OrganizerError, match="Arquivo de regras não encontrado:"):
        find_rules(tmp_path, tmp_path / "nao-existe.toml")


def test_destination_rules_symlink_is_rejected(tmp_path: Path) -> None:
    real = tmp_path / "real.toml"
    real.write_text("versao = 1\n")
    destination = tmp_path / "destination"
    destination.mkdir()
    link = destination / "sortsafe.toml"
    link.symlink_to(real)
    with pytest.raises(OrganizerError, match="link simbólico"):
        find_rules(destination, None)
    assert find_rules(destination, link) is not None


def test_rules_directory_is_rejected(tmp_path: Path) -> None:
    (tmp_path / "sortsafe.toml").mkdir()
    with pytest.raises(OrganizerError, match="não é um arquivo comum"):
        find_rules(tmp_path, None)


def test_rules_fifo_is_rejected(tmp_path: Path) -> None:
    os.mkfifo(tmp_path / "sortsafe.toml")
    with pytest.raises(OrganizerError, match="não é um arquivo comum"):
        find_rules(tmp_path, None)


def test_large_rules_file_is_rejected(tmp_path: Path) -> None:
    (tmp_path / "sortsafe.toml").write_bytes(b"#" * (MAX_RULES_SIZE + 1))
    with pytest.raises(OrganizerError, match="maior que 1 MiB"):
        find_rules(tmp_path, None)


@pytest.mark.parametrize("content", [b"\xff", b"versao = "])
def test_unreadable_rules_are_rejected(tmp_path: Path, content: bytes) -> None:
    path = tmp_path / "regras.toml"
    path.write_bytes(content)
    with pytest.raises(OrganizerError) as error:
        load_rules(path, follow_symlinks=True)
    assert str(error.value).startswith(f"Regras inválidas em {path}: ")


def test_examples_are_valid() -> None:
    examples = sorted((Path(__file__).parent.parent / "docs" / "exemplos").glob("*.toml"))
    assert {path.name for path in examples} == {"para.toml", "johnny-decimal.toml"}
    for path in examples:
        assert load_rules(path, follow_symlinks=False).rules


@pytest.mark.parametrize("mode", [["tipo"], {"a": 1}, 1])
def test_non_text_mode_is_rejected(mode: object) -> None:
    with pytest.raises(OrganizerError) as error:
        parse_rules({"versao": 1, "modo": mode}, RULES_PATH)
    assert str(error.value) == PREFIX + "modo: use tipo, data ou hibrido"


def test_name_pattern_matches_decomposed_unicode() -> None:
    rules = parse_rules(_rules({"pasta": "R", "nome": "relatório*"}), RULES_PATH)
    assert rules.folder_for(unicodedata.normalize("NFD", "relatório.pdf")) == ("R",)


def test_deeply_nested_toml_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "regras.toml"
    path.write_text("x = " + "[" * 100_000)
    with pytest.raises(OrganizerError) as error:
        load_rules(path, follow_symlinks=True)
    assert str(error.value).startswith(f"Regras inválidas em {path}: ")

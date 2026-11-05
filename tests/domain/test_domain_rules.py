import unicodedata
from pathlib import Path
from typing import Any

import pytest

from sortsafe.domain.categories import Mode
from sortsafe.domain.errors import OrganizerError
from sortsafe.domain.rules import parse_rules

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
    # Sem nome antes da extensão a regra não casa; ".tar.gz" vira nome ".tar" + sufixo ".gz".
    assert rules.folder_for(".tar.gz") == ("Compactados",)


def test_custom_compound_rule_beats_builtin_category() -> None:
    rules = parse_rules(_rules({"pasta": "Backups", "extensoes": ".tar.gz"}), RULES_PATH)
    assert rules.folder_for("dados.tar.gz") == ("Backups",)
    assert rules.folder_for("dados.tar.xz") == ("Compactados",)


def test_installers_category_is_accepted_in_folders() -> None:
    rules = parse_rules({"versao": 1, "pastas": {"Instaladores": "Apps"}}, RULES_PATH)
    assert rules.folder_for("app.dmg") == ("Apps",)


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
        ({"versao": 1, "modo": "x"}, "modo: use tipo ou hibrido"),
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


@pytest.mark.parametrize("mode", [["tipo"], {"a": 1}, 1])
def test_non_text_mode_is_rejected(mode: object) -> None:
    with pytest.raises(OrganizerError) as error:
        parse_rules({"versao": 1, "modo": mode}, RULES_PATH)
    assert str(error.value) == PREFIX + "modo: use tipo ou hibrido"


def test_name_pattern_matches_decomposed_unicode() -> None:
    rules = parse_rules(_rules({"pasta": "R", "nome": "relatório*"}), RULES_PATH)
    assert rules.folder_for(unicodedata.normalize("NFD", "relatório.pdf")) == ("R",)


def test_date_mode_is_rejected_in_rules() -> None:
    # O modo data não usa categorias, então um arquivo de regras nunca pode escolhê-lo.
    with pytest.raises(OrganizerError) as error:
        parse_rules({"versao": 1, "modo": "data"}, RULES_PATH)
    assert str(error.value) == PREFIX + "modo: use tipo ou hibrido (o modo data não usa regras)"

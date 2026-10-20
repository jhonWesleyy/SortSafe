from datetime import datetime
from itertools import islice
from pathlib import Path

from sortsafe.domain.categories import Mode, category_for
from sortsafe.domain.planning import candidate_paths, target_parts
from sortsafe.domain.rules import parse_rules

MTIME = datetime(2024, 3, 15).timestamp()


def test_target_parts_by_mode() -> None:
    assert target_parts("a.txt", MTIME, Mode.TYPE, None) == ("Documentos",)
    assert target_parts("a.txt", MTIME, Mode.DATE, None) == ("2024", "03")
    assert target_parts("a.txt", MTIME, Mode.HYBRID, None) == ("Documentos", "2024", "03")


def test_target_parts_uses_rule_folder() -> None:
    rules = parse_rules({"versao": 1, "regras": [{"pasta": "A/B", "nome": "a*"}]}, Path("/x"))
    assert target_parts("a.txt", MTIME, Mode.HYBRID, rules) == ("A", "B", "2024", "03")


def test_candidate_paths_sequence() -> None:
    first = list(islice(candidate_paths(Path("/d/foto.tar.gz")), 3))
    assert first == [
        Path("/d/foto.tar.gz"),
        Path("/d/foto.tar (1).gz"),
        Path("/d/foto.tar (2).gz"),
    ]


def test_category_for() -> None:
    assert category_for("FOTO.PNG") == "Imagens"
    assert category_for("semextensao") == "Outros"

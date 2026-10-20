from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import pytest

from sortsafe.domain.categories import Mode
from sortsafe.domain.errors import OrganizerError
from sortsafe.domain.records import (
    dir_entry,
    header_entry,
    move_entry,
    parse_lines,
    parse_record,
    undone_entry,
)

RUN_ID = "20261018-143005-0a1b2c"
SOURCE, DESTINATION = Path("/data/source"), Path("/data/destination")
RECORD_PATH = Path(f"/data/destination/.sortsafe/execucoes/{RUN_ID}.jsonl")


def _entries(*extra: dict[str, object]) -> list[dict[str, object]]:
    started = datetime(2026, 10, 18, 14, 30, 5, tzinfo=timezone(timedelta(hours=-3)))
    return [header_entry(RUN_ID, started, SOURCE, DESTINATION, Mode.TYPE), *extra]


def test_entries_have_current_keys() -> None:
    now = datetime(2026, 10, 18, 14, 30, 5, tzinfo=timezone(timedelta(hours=-3)))
    header = header_entry(RUN_ID, now, SOURCE, DESTINATION, Mode.HYBRID)
    assert header == {
        "tipo": "execucao",
        "versao": 1,
        "id": RUN_ID,
        "inicio": "2026-10-18T14:30:05-03:00",
        "origem": "/data/source",
        "destino": "/data/destination",
        "modo": "hibrido",
    }
    assert dir_entry(Path("/d/x")) == {"tipo": "pasta", "caminho": "/d/x"}
    assert move_entry(Path("/s/a"), Path("/d/a")) == {
        "tipo": "movido",
        "de": "/s/a",
        "para": "/d/a",
    }
    assert undone_entry(now, returned=1, not_found=2, failed=3) == {
        "tipo": "desfeita",
        "em": "2026-10-18T14:30:05-03:00",
        "devolvidos": 1,
        "nao_encontrados": 2,
        "falhas": 3,
    }


def test_parse_lines_ignores_truncated_and_nul_lines() -> None:
    assert parse_lines(RECORD_PATH, b'{"a": 1}\n\0\0\n{"b"') == [{"a": 1}]


def test_parse_lines_refuses_malformed() -> None:
    with pytest.raises(OrganizerError, match="conteúdo malformado"):
        parse_lines(RECORD_PATH, b"[1]\n")


def test_parse_record_accepts_valid_record() -> None:
    entries = _entries(
        dir_entry(DESTINATION / "Documentos"),
        move_entry(SOURCE / "a.txt", DESTINATION / "Documentos" / "a.txt"),
    )
    record = parse_record(RECORD_PATH, entries, DESTINATION)
    assert record.run_id == RUN_ID
    assert record.source == SOURCE
    assert record.moves == [(SOURCE / "a.txt", DESTINATION / "Documentos" / "a.txt")]
    assert record.created_dirs == [DESTINATION / "Documentos"]


def test_parse_record_refuses_move_outside_source() -> None:
    entries = _entries(move_entry(Path("/other/a.txt"), DESTINATION / "a.txt"))
    with pytest.raises(OrganizerError, match="'de' fora da origem"):
        parse_record(RECORD_PATH, entries, DESTINATION)


def test_parse_record_refuses_move_outside_destination() -> None:
    entries = _entries(move_entry(SOURCE / "a.txt", Path("/other/a.txt")))
    with pytest.raises(OrganizerError, match="'para' fora do destino"):
        parse_record(RECORD_PATH, entries, DESTINATION)


def test_parse_record_refuses_hidden_original() -> None:
    # A organização nunca move ocultos: uma linha assim só pode ter sido forjada.
    entries = _entries(move_entry(SOURCE / ".zshrc", DESTINATION / "Outros" / ".zshrc"))
    with pytest.raises(OrganizerError, match="'de' é um arquivo oculto"):
        parse_record(RECORD_PATH, entries, DESTINATION)


def test_parse_record_refuses_hidden_part_in_target() -> None:
    # Nem categorias, nem datas, nem regras criam partes ocultas; ex.: `.sortsafe/` é forjado.
    target = DESTINATION / ".sortsafe" / "a.txt"
    entries = _entries(move_entry(SOURCE / "a.txt", target))
    with pytest.raises(OrganizerError, match="'para' com parte oculta"):
        parse_record(RECORD_PATH, entries, DESTINATION)


def test_parse_record_refuses_hidden_created_dir() -> None:
    entries = _entries(dir_entry(DESTINATION / "Documentos" / ".oculta"))
    with pytest.raises(OrganizerError, match="pasta com parte oculta"):
        parse_record(RECORD_PATH, entries, DESTINATION)


def test_parse_record_accepts_destination_inside_hidden_folder() -> None:
    # Só as partes abaixo do destino importam; o destino pode estar numa pasta oculta.
    destination = Path("/data/.arquivo/destination")
    record_path = destination / ".sortsafe" / "execucoes" / f"{RUN_ID}.jsonl"
    started = datetime(2026, 10, 18, 14, 30, 5, tzinfo=UTC)
    entries = [
        header_entry(RUN_ID, started, SOURCE, destination, Mode.TYPE),
        dir_entry(destination / "Documentos"),
        move_entry(SOURCE / "a.txt", destination / "Documentos" / "a (1).txt"),
    ]
    record = parse_record(record_path, entries, destination)
    assert record.moves == [(SOURCE / "a.txt", destination / "Documentos" / "a (1).txt")]


def _header(**changes: object) -> dict[str, object]:
    return {**_entries()[0], **changes}


@pytest.mark.parametrize(
    ("entries", "reason"),
    [
        ([], "registro vazio"),
        ([_header(versao=2)], "cabeçalho ausente ou versão desconhecida"),
        ([_header(tipo="outro")], "cabeçalho ausente ou versão desconhecida"),
        ([_header(destino="/elsewhere")], "o registro pertence a outro destino"),
        ([_header(id="20261018-143005-0A1B2C")], "identificador inválido"),
        ([_header(id="20261018-143005-ffffff")], "identificador inválido"),
        ([_header(origem="relativa")], "caminho inválido em 'origem'"),
        ([_header(origem="/data/a/../source")], "caminho inválido em 'origem'"),
        ([_header(origem="/data//source")], "caminho inválido em 'origem'"),
        ([_header(), {"tipo": "movido", "de": "/data/source/a.txt"}], "caminho inválido em 'para'"),
        ([_header(), {"tipo": "outro"}], "tipo de linha desconhecido: 'outro'"),
    ],
)
def test_parse_record_refusals(entries: list[dict[str, object]], reason: str) -> None:
    with pytest.raises(OrganizerError) as error:
        parse_record(RECORD_PATH, entries, DESTINATION)
    assert str(error.value) == f"Registro recusado ({RECORD_PATH}): {reason}."

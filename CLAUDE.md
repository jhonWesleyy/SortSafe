# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Visão geral

CLI Python (`organizador`) que organiza os arquivos diretamente dentro de uma pasta por tipo, data (ano/mês) ou modo híbrido (tipo/ano/mês). Código em `src/organizador_arquivos/`, testes em `tests/`. Textos de usuário, mensagens de log, nomes de opções e docstrings são em português; identificadores no código são em inglês.

O projeto é versionado com git e desenvolvido exclusivamente com o Claude Code.

## Comandos

Python 3.11+, `uv` para ambiente e dependências, Ruff (lint, `line-length = 100`), Pyright em modo estrito (cobre `src` e `tests`) e pytest.

```bash
uv sync --all-groups
uv run pytest
uv run pytest tests/test_core.py::test_collision_gets_safe_suffix   # um único teste
uv run pytest -k dry_run                                             # por nome
uv run ruff check .
uv run ruff format .
uv run pyright
uv run organizador --help
```

O pytest já usa `pythonpath = ["src"]`, então os testes importam `organizador_arquivos` sem instalação.

## Arquitetura

- `core.py` contém toda a lógica e não depende da CLI. A entrada é `organize(OrganizerOptions, *, progress=True) -> RunSummary`; os testes chamam essa função diretamente com `progress=False`.
- `cli.py` só faz parsing (`--origem`, `--destino`, `--modo`, `--dry-run`), pergunta via `input()` os caminhos omitidos e traduz o resultado em código de saída: `0` sucesso, `1` se houve falhas de arquivo, `2` para `OrganizerError`/`OSError` de validação.
- Fluxo de `organize`: `validate_paths` (resolve caminhos; rejeita origem inexistente, destino igual ou dentro da origem, destino que é arquivo) → cria o destino → configura o log → lista apenas arquivos no nível superior da origem, em ordem `casefold` → para cada um calcula o alvo com `_target_for` e aplica `_collision_safe_path` (`nome (1).ext`, `nome (2).ext`...) → move com `shutil.move` ou só registra em dry-run.
- Categorias por extensão ficam no dicionário `EXTENSION_TYPES`; extensões desconhecidas vão para `Outros`. A data vem de `st_mtime`.
- `Mode` é um `StrEnum` cujos valores (`tipo`, `data`, `hibrido`) são os próprios valores aceitos por `--modo`; padrão `hibrido`.
- Log persistente em `<destino>/organizador.log`, com um logger nomeado por destino; os handlers são removidos e fechados ao fim de cada execução, para evitar handlers duplicados entre chamadas no mesmo processo.
- Em `RunSummary`, `skipped` conta as ações simuladas no dry-run. Mesmo em dry-run o destino é criado e o log é escrito.
- Falhas de `OSError` por arquivo são registradas e contadas sem interromper o lote.

## Regras

- Mantenha type hints compatíveis com Python 3.11+ e passe no Pyright estrito.
- Cubra comportamento novo com testes em `tests/`. Execute pytest, Ruff e Pyright antes de concluir.
- Trate operações de arquivos com cuidado: não sobrescreva nem remova dados sem pedido explícito. Preserve as garantias atuais (sem recursão em subpastas, sem sobrescrever em colisões, destino fora da origem).

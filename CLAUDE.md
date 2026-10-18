# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Visão geral

CLI Python **SortSafe** (pacote e comando `sortsafe`) que organiza os arquivos diretamente dentro de uma pasta por tipo, data (ano/mês) ou modo híbrido (tipo/ano/mês). Código em `src/sortsafe/`, testes em `tests/`. Textos de usuário, mensagens de log, nomes de opções e docstrings são em português; identificadores no código são em inglês.

O projeto é versionado com git e desenvolvido exclusivamente com o Claude Code.

Antes chamado **organizador-arquivos** (renomeado em 2026-10-17). Nomes antigos em histórico, logs ou commits se referem a este projeto: pasta `~/projetos/organizador-arquivos` → `~/projetos/SortSafe`, módulo `organizador_arquivos` → `sortsafe`, comando `organizador` → `sortsafe`, log `organizador.log` → `sortsafe.log`, repositório `jhonWesleyy/organizador-arquivos` → `jhonWesleyy/SortSafe`.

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
uv run sortsafe --help
```

O CI (`.github/workflows/ci.yml`) roda esses mesmos comandos a cada push na `main` e em PRs, em Ubuntu (Python 3.11 e 3.14) e macOS (3.14); `uv sync --locked` falha se o `uv.lock` estiver desatualizado.

O pytest já usa `pythonpath = ["src"]`, então os testes importam `sortsafe` sem instalação.

## Arquitetura

- `core.py` contém toda a lógica e não depende da CLI. A entrada é `organize(OrganizerOptions, *, progress=True) -> RunSummary`; os testes chamam essa função diretamente com `progress=False`.
- `cli.py` só faz parsing (`--origem`, `--destino`, `--modo`, `--dry-run`), pergunta via `input()` os caminhos omitidos, só mostra a barra de progresso se `stdout` for um terminal e traduz o resultado em código de saída: `0` sucesso, `1` se houve falhas de arquivo, `2` para `OrganizerError`/`OSError` de validação (inclui resposta vazia no prompt), `130` se o prompt for cancelado (Ctrl+C/Ctrl+D). Erros vão para `stderr`.
- Fluxo de `organize`: `validate_paths` (resolve caminhos; rejeita origem inexistente, destino igual ou dentro da origem, destino que é arquivo) → cria o destino → configura o log → lista apenas arquivos não ocultos (sem `.` inicial) no nível superior da origem, em ordem `casefold` → para cada um calcula o alvo com `_target_for` → move com `_move_to_free_path`, que tenta `nome.ext`, `nome (1).ext`, `nome (2).ext`... via `move_without_overwrite`; em dry-run só registra o alvo previsto por `_collision_safe_path`, que também evita os alvos já previstos no mesmo lote (conjunto `simulated`), para a simulação bater com a execução real.
- Categorias por extensão ficam no dicionário `EXTENSION_TYPES`; extensões desconhecidas vão para `Outros`. A data vem de `st_mtime`.
- `Mode` é um `StrEnum` cujos valores (`tipo`, `data`, `hibrido`) são os próprios valores aceitos por `--modo`; padrão `hibrido`.
- Log persistente em `<destino>/sortsafe.log`, aberto por `_NoFollowFileHandler` (`O_NOFOLLOW`: se o log for link simbólico, `organize` levanta `OrganizerError`); nomes de arquivo passam por `_printable`, que escapa caracteres de controle para não forjar linhas. Um logger nomeado por destino; os handlers são removidos e fechados ao fim de cada execução, para evitar handlers duplicados entre chamadas no mesmo processo.
- Em `RunSummary`, `skipped` conta as ações simuladas no dry-run. Mesmo em dry-run o destino é criado e o log é escrito.
- `move_without_overwrite` cria o alvo de forma atômica (`os.link` sem seguir symlinks + `unlink`; se o hard link falhar, cópia com abertura exclusiva `xb` — permissões e datas aplicadas pelo descritor, nunca pelo nome — ou recriação do symlink) e levanta `FileExistsError` se o alvo existir. Não troque por `shutil.move`/`os.rename`, que sobrescrevem no POSIX.
- `_make_real_dirs` cria as subpastas de categoria/data e recusa (com `NotADirectoryError`, contado como falha do arquivo) qualquer uma que seja link simbólico, para um link plantado no destino não desviar arquivos.
- Falhas de `OSError` por arquivo são registradas e contadas sem interromper o lote.

## Regras

- Mantenha type hints compatíveis com Python 3.11+ e passe no Pyright estrito.
- Cubra comportamento novo com testes em `tests/`. Execute pytest, Ruff e Pyright antes de concluir.
- Trate operações de arquivos com cuidado: não sobrescreva nem remova dados sem pedido explícito. Preserve as garantias atuais (sem recursão em subpastas, ocultos ignorados, sem sobrescrever em colisões nem em corrida, destino fora da origem, sem seguir links simbólicos no destino).

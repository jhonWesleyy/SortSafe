# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Visão geral

CLI Python **SortSafe** (pacote e comando `sortsafe`) que organiza os arquivos diretamente dentro de uma pasta por tipo, data (ano/mês) ou modo híbrido (tipo/ano/mês). Código em `src/sortsafe/`, testes em `tests/`. Textos de usuário, mensagens de log, nomes de opções e docstrings são em português; identificadores no código são em inglês.

O projeto é versionado com git e desenvolvido exclusivamente com o Claude Code.

Antes chamado **organizador-arquivos** (renomeado em 2026-10-17). Nomes antigos em histórico, logs ou commits se referem a este projeto: pasta `~/projetos/organizador-arquivos` → `~/projetos/SortSafe`, módulo `organizador_arquivos` → `sortsafe`, comando `organizador` → `sortsafe`, log `organizador.log` → `sortsafe.log`, repositório `jhonWesleyy/organizador-arquivos` → `jhonWesleyy/SortSafe`.

## Comandos

Python 3.14+, `uv` para ambiente e dependências, Ruff (lint, `line-length = 100`), Pyright em modo estrito (cobre `src` e `tests`) e pytest.

```bash
uv sync --all-groups
uv run pytest
uv run pytest tests/test_organize.py::test_collision_gets_safe_suffix   # um único teste
uv run pytest -k dry_run                                             # por nome
uv run ruff check .
uv run ruff format .
uv run pyright
uv run sortsafe --help
```

O CI (`.github/workflows/ci.yml`) roda esses mesmos comandos a cada push na `main` e em PRs, em Ubuntu (Python 3.14 e 3.15) e macOS (3.14); `uv sync --locked` falha se o `uv.lock` estiver desatualizado.

O pytest já usa `pythonpath = ["src"]`, então os testes importam `sortsafe` sem instalação.

## Arquitetura

- Camadas, de dentro para fora (as regras de dependência são verificadas por `tests/test_architecture.py`, que lê o código com `ast`):
  - `domain/` é puro (sem disco, log nem `os`/`shutil`/`io`/`logging`/`tomllib`/`stat`, e sem importar nada de `sortsafe` fora de `domain`): `errors.py` (`OrganizerError`, `NothingToUndoError`), `categories.py` (`Mode`, `EXTENSION_TYPES`, `category_for`), `rules.py` (`Rules`, `parse_rules`), `planning.py` (`target_parts`, `candidate_paths`) e `records.py` (formato e validação dos registros do desfazer).
  - Casca de E/S: `fs.py` (operações de disco protegidas), `log.py`, `history.py` e `rules_file.py`. Podem importar `domain/`, mas nunca `organize`, `undo` nem `cli`.
  - Casos de uso: `organize.py` (`organize(OrganizerOptions, *, on_progress=None) -> RunSummary`) e `undo.py`; usam `domain/` e a casca, nunca `cli`.
  - `cli.py` é a camada externa. `on_progress(atual, total)` é um retorno de chamada opcional; `show_progress` vive em `cli.py`; os testes chamam `organize` direto, sem `on_progress`.
  - Sem `import` dentro de funções e nenhuma função com mais de 40 linhas (também verificado pelo teste de arquitetura): `organize` e `undo` são uma sequência de passos com nome (`_process_file`, `_return_file`, ...), e cada proteção de disco fica junto da operação que protege.
- `cli.py` só faz parsing (`--origem`, `--destino`, `--modo` (sem padrão no argparse, para a precedência das regras), `--regras`, `--dry-run`; se `argv[1] == "desfazer"`, despacha para `_main_undo` com parser próprio `--destino`/`--dry-run`, mantendo a forma sem subcomando intacta), pergunta via `input()` os caminhos omitidos, só mostra a barra de progresso se `stdout` for um terminal e traduz o resultado em código de saída: `0` sucesso, `1` se houve falhas de arquivo, `2` para `OrganizerError`/`OSError` de validação (inclui resposta vazia no prompt), `130` se o prompt for cancelado (Ctrl+C/Ctrl+D). Erros vão para `stderr`.
- Fluxo de `organize`: `validate_paths` (resolve caminhos; rejeita origem inexistente, destino igual ou dentro da origem, destino que é arquivo) → `find_rules` (antes de criar qualquer coisa) e modo efetivo (`--modo` > `modo` das regras > `hibrido`) → cria o destino → configura o log → lista apenas arquivos não ocultos (sem `.` inicial) no nível superior da origem, em ordem `casefold` → para cada um calcula o alvo com `_target_for` (que usa `domain.planning.target_parts`) → move com `move_to_free_path`, que tenta `nome.ext`, `nome (1).ext`, `nome (2).ext`... via `move_without_overwrite`; em dry-run só registra o alvo previsto por `collision_safe_path`, que também evita os alvos já previstos no mesmo lote (conjunto `simulated`), para a simulação bater com a execução real.
- Categorias por extensão ficam no dicionário `EXTENSION_TYPES` (`domain/categories.py`); extensões desconhecidas vão para `Outros`. A data vem de `st_mtime`.
- `rules_file.py`: `find_rules(destination, explicit)` carrega `--regras` (seguindo links) ou `<destino>/sortsafe.toml` (`O_NOFOLLOW`; também `O_NONBLOCK`, só arquivo regular, até `MAX_RULES_SIZE` = 1 MiB), ou devolve `None`. `load_rules` lê o arquivo e `domain.rules.parse_rules` valida o `tomllib` já carregado (chaves desconhecidas são erro; `versao` int igual a 1; pastas relativas, sem partes vazias, sem partes com `.` inicial, sem caracteres `Cc`) e levanta `OrganizerError` `Regras inválidas em <caminho>: <local>: <motivo>`. `Rules.folder_for(nome)` devolve a pasta (tupla de partes) da primeira `[[regras]]` que casar (`nome` glob com NFC + `casefold`, `extensoes` por sufixo; ambos presentes = "e"), senão a categoria embutida trocada por `[pastas]`; ela substitui a categoria em `_target_for` nos modos `tipo` e `hibrido`. `modo = "data"` no arquivo é inválido (o modo data não usa regras); com `--modo data` na linha de comando, `--regras` é erro e o `sortsafe.toml` do destino é ignorado (com linha no log). Um `--regras` que esteja diretamente na origem é retirado da lista de arquivos (não é organizado). `RunSummary.rules` traz o caminho usado; a CLI mostra `Regras:`. Exemplos em `docs/exemplos/` são validados por `test_examples_are_valid`.
- `Mode` é um `StrEnum` cujos valores (`tipo`, `data`, `hibrido`) são os próprios valores aceitos por `--modo`; padrão `hibrido`.
- Log persistente em `<destino>/sortsafe.log`, aberto por `_NoFollowFileHandler` (`O_NOFOLLOW`: se o log for link simbólico, `organize` levanta `OrganizerError`); nomes de arquivo passam por `printable`, que escapa caracteres de controle para não forjar linhas. Um logger nomeado por destino; os handlers são removidos e fechados ao fim de cada execução, para evitar handlers duplicados entre chamadas no mesmo processo.
- Em `RunSummary`, `skipped` conta as ações simuladas no dry-run e `already_in_place` os arquivos cujo alvo é o próprio arquivo (origem dentro do destino, que é permitido): eles não são movidos nem simulados, geram a linha `Já organizado <caminho>` no log, `ja_organizados=N` no `Fim:` e `N já organizados` no resumo da CLI, os dois só quando N > 0, e não contam como falha. Mesmo em dry-run o destino é criado e o log é escrito.
- `move_without_overwrite` cria o alvo de forma atômica (`os.link` sem seguir symlinks + `unlink`; se o hard link falhar, cópia com abertura exclusiva `xb` — permissões e datas aplicadas pelo descritor, nunca pelo nome — ou recriação do symlink) e levanta `FileExistsError` se o alvo existir. Se o `unlink` da origem falhar, apaga o alvo recém-criado (ignorando falha ao apagá-lo) e relança a exceção original, para não deixar cópia fora do histórico; captura só `OSError`, nunca `BaseException`, e nunca apaga a origem nesse caminho. Não troque por `shutil.move`/`os.rename`, que sobrescrevem no POSIX.
- `make_real_dirs` cria as subpastas de categoria/data e recusa (com `NotADirectoryError`, contado como falha do arquivo) qualquer uma que seja link simbólico, para um link plantado no destino não desviar arquivos.
- Falhas de `OSError` por arquivo são registradas e contadas sem interromper o lote.
- `history.py`: `RunRecorder` grava, só em execuções reais e só a partir do primeiro evento, `<destino>/.sortsafe/execucoes/<id>.jsonl` (JSON Lines com `flush` por linha: `execucao`, `pasta` para cada pasta criada por `make_real_dirs`, `movido` com `de`/`para`, e `desfeita` ao ser desfeito). `<id>` é `AAAAMMDD-HHMMSS-<microssegundos em 6 hex>` em UTC, ordenável pelo tempo. Cada linha vai num único `os.write`; uma falha de gravação trava o recorder (`open` passa a levantar `OSError`, então nenhum arquivo é movido sem registro), e `close` apaga registro e entrada do índice se nenhum `movido` foi gravado. Na leitura, o último pedaço sem `\n` (linha truncada) e linhas só com NUL/espaço são ignorados, e só arquivos cujo nome segue o formato do id são considerados (ignora `._*` do macOS). Em execução real com arquivos, `organize` abre o registro antes do laço e levanta `OrganizerError` se não conseguir (sem histórico, nada é movido). `mark_undone` apaga a entrada do índice, para um registro desfeito não poder ser reaberto. `XDG_STATE_HOME` relativo é ignorado. `collision_safe_path` usa `lexists`, para um link quebrado contar como ocupado. Pastas `0o700` sem seguir links; arquivo `0o600` com `O_EXCL | O_NOFOLLOW`. `load_pending_run` devolve o registro mais recente sem `desfeita` e o recusa (`OrganizerError`) se for link, de outro dono, gravável por grupo/outros, malformado, de outro destino, com caminho relativo/não normalizado/com `..`, com `de` fora da origem (deve ficar diretamente nela) ou oculto (nome com `.` inicial, que a organização nunca move) ou `para`/`pasta` fora do destino ou com parte oculta abaixo dele (ex.: `.sortsafe/`), com `id` fora do formato ou diferente do nome do arquivo, ou sem entrada correspondente (mesmos `id`/`origem`/`destino`) no índice local `index_dir()` = `$XDG_STATE_HOME/sortsafe/execucoes/<id>.json` (padrão `~/.local/state`), gravado antes do registro com os mesmos modos. O índice existe porque discos externos que ignoram donos tornariam as checagens de dono/permissão inúteis. Os testes isolam o índice com a fixture autouse de `tests/conftest.py` (`XDG_STATE_HOME` temporário); não use `monkeypatch.undo()` nos testes, que desfaria esse isolamento.
- `undo.py`: `undo(destination, *, dry_run=False, on_progress=None) -> UndoSummary` percorre os `movido` em ordem inversa; pula (não encontrado) o que não existe (`lexists`), recusa (falha) se alguma pasta entre o destino e o arquivo for link, recria a pasta de origem e devolve com `move_to_free_path`; depois remove com `os.rmdir` as pastas registradas que ficaram vazias e marca o registro como desfeito (mesmo com pulados/falhas); se a marcação falhar, os arquivos já voltaram e `UndoSummary.mark_error` traz o motivo (a CLI avisa em `stderr` e sai com `1`). `NothingToUndoError` (subclasse de `OrganizerError`) quando não há registro pendente. Na CLI: `0` tudo devolvido, `1` não encontrados ou falhas, `2` erro/nada a desfazer, `130` cancelado.

## Regras

- Mantenha type hints compatíveis com Python 3.14+ e passe no Pyright estrito.
- Cubra comportamento novo com testes em `tests/`. Execute pytest, Ruff e Pyright antes de concluir.
- Trate operações de arquivos com cuidado: não sobrescreva nem remova dados sem pedido explícito. Preserve as garantias atuais (sem recursão em subpastas, ocultos ignorados, sem sobrescrever em colisões nem em corrida, destino fora da origem, sem seguir links simbólicos no destino, desfazer nunca sobrescreve e só aceita registros válidos e privados, regras só escolhem subpastas do destino).

# Modernização (Python 3.14, núcleo puro, desempenho) — Plano de implementação

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Subir o mínimo para Python 3.14, separar a lógica pura (`sortsafe.domain`) do que mexe no disco sem mudar nenhum comportamento visível, e medir o desempenho, otimizando só com ganho ≥ 10%.

**Architecture:** "Núcleo funcional, casca imperativa". `domain/` (puro) ← casca (`fs`, `log`, `history`, `rules_file`) ← casos de uso (`organize`, `undo`) ← `cli`. Um teste de arquitetura com `ast` garante as direções de import e o tamanho das funções. Os testes atuais continuam com as mesmas asserções, provando que nada mudou.

**Tech Stack:** Python 3.14 (biblioteca padrão), uv, pytest, Ruff, Pyright estrito, GitHub Actions.

**Spec:** `docs/superpowers/specs/2026-10-19-modernizacao-design.md`

## Global Constraints

- Python `>=3.14`; Ruff `target-version = "py314"`, `line-length = 100`; Pyright `pythonVersion = "3.14"`, estrito; sem dependências novas de execução.
- Nenhuma mudança visível: saída da CLI, códigos de saída, mensagens de erro, linhas do `sortsafe.log`, formato do `.jsonl` e do índice.
- Testes existentes: só podem mudar imports, alvos de `monkeypatch` e a troca de `progress=False` (removido). **Nenhuma asserção muda.**
- Garantias de CLAUDE.md intactas; as proteções de cada operação de disco ficam juntas e legíveis num lugar só.
- `domain/` não importa `os`, `shutil`, `io`, `logging`, `tomllib`, `stat`, nem módulos de `sortsafe` fora de `domain`; usa `pathlib` só como valor e `posixpath` para operações de texto em caminhos.
- Textos para o usuário em português, identificadores em inglês, densidade de comentários atual (comentários de segurança acompanham o código que protegem).
- Cada task termina com `uv run pytest`, `uv run ruff check .`, `uv run ruff format --check .` e `uv run pyright` passando.

## Review Focus

1. Registros gravados **antes** da refatoração precisam continuar desfazíveis (Task 3: `test_golden_record_is_undoable`, com `.jsonl` e índice escritos literalmente no formato atual).
2. As linhas do `sortsafe.log` (sem o carimbo de hora) não podem mudar de texto nem de ordem (Task 4: `test_log_lines_unchanged`, escrito e verde **antes** de mover o código).
3. A barra de progresso continua aparecendo quando a saída é terminal, agora vinda da CLI (Task 4: `test_progress_bar_is_shown_on_terminal`).
4. No 3.15 (rc), a suíte inteira precisa passar localmente (Task 1, Step 4).
5. Otimizações de listagem não podem mudar a semântica de links na origem: um link para arquivo é organizado como link, com a data do alvo (Task 6: `test_symlink_in_source_uses_target_mtime`, escrito antes de qualquer otimização).

---

## File Structure

```
src/sortsafe/
  domain/__init__.py   (vazio)
  domain/errors.py     OrganizerError, NothingToUndoError
  domain/categories.py Mode, EXTENSION_TYPES, category_for(name)
  domain/rules.py      Rule, Rules, parse_rules + constantes de chaves
  domain/planning.py   target_parts(...), candidate_paths(...)
  domain/records.py    VERSION, RUN_ID_PATTERN, new_run_id, RunRecord, construtores de linha, parse_lines, parse_record
  fs.py                list_source_files, make_real_dirs, check_real_dirs, move_without_overwrite, move_to_free_path, collision_safe_path
  log.py               configure_log, close_log, printable
  history.py           RECORDS_DIR, INDEX_DIR, index_dir, RunRecorder, load_pending_run, mark_undone
  rules_file.py        RULES_FILE, MAX_RULES_SIZE, load_rules, find_rules
  organize.py          OrganizerOptions, RunSummary, validate_paths, organize
  undo.py              UndoSummary, undo
  cli.py               + show_progress
removidos: core.py, rules.py
tests/
  domain/test_domain_planning.py, domain/test_domain_records.py, domain/test_domain_rules.py (parte pura de test_rules.py; nomes únicos porque tests/ não tem __init__.py)
  test_architecture.py
  test_core.py renomeado para test_organize.py (testes de disco atuais)
scripts/benchmark.py
docs/superpowers/specs/2026-10-19-modernizacao-desempenho.md
```

---

### Task 1: Python 3.14 como mínimo

**Files:**
- Modify: `pyproject.toml`, `uv.lock`, `.github/workflows/ci.yml`, `src/sortsafe/*.py`, `tests/*.py` (remoção de `from __future__ import annotations` e correções do Ruff), `README.md` (Requisitos), `CLAUDE.md` (Comandos/CI)

**Interfaces:**
- Produces: projeto declarado e checado como 3.14+; nenhum símbolo novo.

- [ ] **Step 1: Ajustar a configuração.** `requires-python = ">=3.14"`, `[tool.ruff] target-version = "py314"`, `[tool.pyright] pythonVersion = "3.14"`. Rodar `uv lock`.
- [ ] **Step 2: Rodar** `uv run ruff check .` — Expected: novas sugestões `UP` (ex.: remoção de `from __future__ import annotations`, aspas em anotações). Aplicar com `uv run ruff check . --fix`, revisar o diff uma a uma (nenhuma deve alterar comportamento), remover manualmente qualquer `from __future__ import annotations` que sobrar. Imports em `if TYPE_CHECKING:` continuam válidos (anotações adiadas, PEP 649).
- [ ] **Step 3: CI.** Matriz: `ubuntu-latest` 3.14 e `macos-latest` 3.14 (bloqueantes) e `ubuntu-latest` 3.15 com `allow-prereleases`/pré-lançamento habilitado e `continue-on-error: true` só nessa linha (campo de matriz `experimental: true` usado em `continue-on-error: ${{ matrix.experimental }}`), com comentário: "3.15 em pré-lançamento: só aviso, até o 3.15.0 final". Atualizar `actions/checkout` para `@v7` e `astral-sh/setup-uv` para `@v10` (versões principais atuais em 2026-10-19; conferir com `gh api repos/<repo>/releases/latest` e ajustar se mudou), conferindo no changelog do setup-uv se `python-version`/`enable-cache` mudaram de nome.
- [ ] **Step 4: Run** os quatro comandos no 3.14 — Expected: PASS. Depois `uv run --python 3.15 pytest` (baixa o 3.15.0rc2) — Expected: PASS; se falhar, registrar o motivo no ledger e corrigir só se a correção também valer no 3.14.
- [ ] **Step 5: Docs.** README "Requisitos": Python 3.14+. CLAUDE.md: "Python 3.14+" e a nova matriz do CI.
- [ ] **Step 6: Commit** — `git commit -m "Sobe o mínimo para Python 3.14 e testa o 3.15 no CI"`

---

### Task 2: Domínio puro — erros, categorias, regras e planejamento

**Files:**
- Create: `src/sortsafe/domain/__init__.py`, `domain/errors.py`, `domain/categories.py`, `domain/rules.py`, `domain/planning.py`
- Modify: `src/sortsafe/core.py`, `src/sortsafe/rules.py` (passam a importar do domínio; nada é removido ainda), `src/sortsafe/undo.py` (`NothingToUndoError` vem de `domain.errors`)
- Create: `tests/domain/test_domain_planning.py`, `tests/domain/test_domain_rules.py` (sem `__init__.py`; os nomes de arquivo precisam ser únicos em toda a pasta `tests/`)
- Modify: `tests/test_rules.py` (os testes de `parse_rules`/`folder_for` saem dele para `tests/domain/test_domain_rules.py`, com as mesmas asserções)

**Interfaces:**
- Produces:
  - `domain.errors`: `class OrganizerError(ValueError)`, `class NothingToUndoError(OrganizerError)` com `__init__(self, destination: Path)` e a mensagem atual.
  - `domain.categories`: `class Mode(StrEnum)`, `EXTENSION_TYPES: dict[str, str]`, `OTHER = "Outros"`, `def category_for(name: str) -> str`.
  - `domain.rules`: `Rule`, `Rules`, `parse_rules(data: dict[str, Any], path: Path) -> Rules` — idênticos aos atuais.
  - `domain.planning`: `def target_parts(name: str, mtime: float, mode: Mode, rules: Rules | None) -> tuple[str, ...]` (pastas relativas ao destino, sem o nome do arquivo; data local via `datetime.fromtimestamp`) e `def candidate_paths(path: Path) -> Iterator[Path]` (`path`, `nome (1).ext`, `nome (2).ext`, ...).

- [ ] **Step 1: Write the failing tests** em `tests/domain/test_domain_planning.py` (sem `tmp_path`, sem disco):
  - `test_target_parts_by_mode`: com `mtime = datetime(2024, 3, 15).timestamp()`, `target_parts("a.txt", mtime, Mode.TYPE, None) == ("Documentos",)`, `Mode.DATE` → `("2024", "03")`, `Mode.HYBRID` → `("Documentos", "2024", "03")`.
  - `test_target_parts_uses_rule_folder`: `Rules` vindas de `parse_rules({"versao": 1, "regras": [{"pasta": "A/B", "nome": "a*"}]}, Path("/x"))`; híbrido → `("A", "B", "2024", "03")`.
  - `test_candidate_paths_sequence`: os três primeiros de `candidate_paths(Path("/d/foto.tar.gz"))` são `/d/foto.tar.gz`, `/d/foto.tar (1).gz`, `/d/foto.tar (2).gz` (comportamento atual de `stem`/`suffix`).
  - `test_category_for`: `"FOTO.PNG"` → `"Imagens"`, `"semextensao"` → `"Outros"`.
  E mover os testes puros de `tests/test_rules.py` (`parse_rules`/`folder_for`) para `tests/domain/test_domain_rules.py`, importando de `sortsafe.domain.rules`.
- [ ] **Step 2: Run** `uv run pytest tests/domain -v` — Expected: FAIL (`ModuleNotFoundError: sortsafe.domain`).
- [ ] **Step 3: Implement** os quatro módulos movendo o código existente (sem reescrever a lógica); `core.py`, `rules.py` e `undo.py` passam a importar deles (`core._target_for` usa `target_parts`, `core._candidate_paths` vira `candidate_paths`).
- [ ] **Step 4: Run** os quatro comandos — Expected: PASS, com todos os testes antigos verdes.
- [ ] **Step 5: Commit** — `git commit -m "Extrai o domínio puro: categorias, regras e planejamento"`

---

### Task 3: Domínio puro — formato e validação dos registros

**Files:**
- Create: `src/sortsafe/domain/records.py`, `tests/domain/test_domain_records.py`
- Modify: `src/sortsafe/history.py` (usa o domínio; mantém disco, permissões e índice)
- Test: `tests/test_history.py` (só imports: `new_run_id` vem de `sortsafe.domain.records`)

**Interfaces:**
- Produces (`domain.records`):
  - `VERSION = 1`, `RUN_ID_PATTERN`, `def new_run_id(now: datetime) -> str`.
  - `@dataclass(frozen=True) class RunRecord` — campos atuais (`path, run_id, source, destination, moves, created_dirs`).
  - Construtores de linha (dicts com as chaves exatas de hoje): `header_entry(run_id: str, started: datetime, source: Path, destination: Path, mode: Mode) -> dict[str, object]`, `dir_entry(path: Path)`, `move_entry(source: Path, target: Path)`, `undone_entry(at: datetime, *, returned: int, not_found: int, failed: int)`.
  - `def refuse(path: Path, reason: str) -> OrganizerError` (mensagem atual `Registro recusado (<path>): <motivo>.`).
  - `def parse_lines(path: Path, data: bytes) -> list[dict[str, object]]` — regras atuais: último pedaço sem `\n` ignorado, linhas só com NUL/espaço ignoradas, malformado → `refuse`.
  - `def is_undone(entries: list[dict[str, object]]) -> bool`.
  - `def parse_record(path: Path, entries: list[dict[str, object]], destination: Path) -> RunRecord` — todas as validações atuais de `_parse` **exceto** o índice; usa `posixpath.isabs`/`posixpath.normpath`.
- Consumes: `Mode` (Task 2), `OrganizerError` (Task 2).
- `history._parse` passa a ser `parse_record(...)` seguido de `_check_index(...)`, na mesma ordem de hoje (as mensagens de erro saem na mesma precedência).

- [ ] **Step 1: Write the failing tests** em `tests/domain/test_domain_records.py` (sem disco):
  - `test_entries_have_current_keys`: `header_entry(...)` tem exatamente `{"tipo": "execucao", "versao": 1, "id", "inicio", "origem", "destino", "modo"}`; `dir_entry` → `{"tipo": "pasta", "caminho"}`; `move_entry` → `{"tipo": "movido", "de", "para"}`; `undone_entry` → `{"tipo": "desfeita", "em", "devolvidos", "nao_encontrados", "falhas"}`.
  - `test_parse_lines_ignores_truncated_and_nul_lines`: `b'{"a": 1}\n\0\0\n{"b"'` → `[{"a": 1}]`.
  - `test_parse_record_accepts_valid_record` e `test_parse_record_refuses_move_outside_source` / `..._outside_destination` (mensagens atuais `'de' fora da origem` / `'para' fora do destino`).
  E em `tests/test_undo.py`, `test_golden_record_is_undoable`: escreve à mão, com `0o600`/`0o700`, `<destino>/.sortsafe/execucoes/20261018-143005-0a1b2c.jsonl` com cabeçalho, uma linha `pasta` e uma `movido` exatamente no formato JSON atual, e a entrada correspondente em `index_dir()`; cria o arquivo em `para`; `undo(destination)` devolve 1 arquivo e remove a pasta.
- [ ] **Step 2: Run** `uv run pytest tests/domain/test_domain_records.py tests/test_undo.py::test_golden_record_is_undoable -v` — Expected: FAIL em `test_domain_records.py` (módulo ausente); `test_golden_record_is_undoable` já **passa** (é teste de caracterização do formato atual — registrar no ledger).
- [ ] **Step 3: Implement** `domain/records.py` movendo a lógica de `history.py`; `history.py` fica com `RECORDS_DIR`, `INDEX_DIR`, `index_dir`, `_make_private_dirs`, `RunRecorder` (usando os construtores), `_check_private`, `_read_entries` (abre sem seguir link, checa privacidade, chama `parse_lines`), `_check_index`, `load_pending_run`, `mark_undone`.
- [ ] **Step 4: Run** os quatro comandos — Expected: PASS.
- [ ] **Step 5: Commit** — `git commit -m "Extrai para o domínio o formato e a validação dos registros"`

---

### Task 4: Casca e casos de uso; fim de `core.py`

**Files:**
- Create: `src/sortsafe/fs.py`, `src/sortsafe/log.py`, `src/sortsafe/rules_file.py`, `src/sortsafe/organize.py`
- Modify: `src/sortsafe/undo.py`, `src/sortsafe/history.py`, `src/sortsafe/cli.py`
- Delete: `src/sortsafe/core.py`, `src/sortsafe/rules.py`
- Test: `tests/test_core.py` → renomear para `tests/test_organize.py`; ajustar imports/alvos em `test_organize.py`, `test_undo.py`, `test_history.py`, `test_cli.py`, `test_rules.py`

**Interfaces:**
- Consumes: domínio (Tasks 2–3).
- Produces:
  - `fs`: `list_source_files(source: Path) -> list[Path]` (não ocultos, `is_file()`, ordem `casefold`), `make_real_dirs(destination: Path, folder: Path) -> list[Path]`, `check_real_dirs(destination: Path, folder: Path) -> None` (ex-`undo._check_real_dirs`), `move_without_overwrite`, `move_to_free_path`, `collision_safe_path` — mesmas assinaturas; `move_to_free_path` chama `move_without_overwrite` pelo nome global do módulo (os testes fazem `monkeypatch.setattr(fs, "move_without_overwrite", ...)`).
  - `log`: `configure_log`, `close_log`, `printable`.
  - `rules_file`: `RULES_FILE`, `MAX_RULES_SIZE`, `load_rules`, `find_rules`.
  - `organize`: `OrganizerOptions`, `RunSummary`, `validate_paths`, `def organize(options: OrganizerOptions, *, on_progress: Callable[[int, int], None] | None = None) -> RunSummary`.
  - `undo`: `UndoSummary`, `def undo(destination: Path, *, dry_run: bool = False, on_progress: Callable[[int, int], None] | None = None) -> UndoSummary`.
  - `cli`: `show_progress(current: int, total: int, width: int = 30) -> None`; passa `on_progress=show_progress` só se `sys.stdout.isatty()`.

- [ ] **Step 1: Write the characterization tests (antes de mover código)**, que devem **passar** já:
  - `tests/test_organize.py` (ainda `test_core.py` neste passo) `test_log_lines_unchanged`: organiza (`Mode.TYPE`) `a.txt` e `b.png` num destino novo, lê o log, remove o prefixo de data/hora (`^\S+ \S+ `) e compara com a lista exata: `INFO Início: origem=<o> destino=<d> modo=tipo dry_run=False regras=nenhuma`, `INFO Movido <o>/a.txt -> <d>/Documentos/a.txt`, `INFO Movido <o>/b.png -> <d>/Imagens/b.png`, `INFO Fim: total=2 movidos=2 simulados=0 falhas=0`.
  - `tests/test_cli.py` `test_progress_bar_is_shown_on_terminal`: `monkeypatch.setattr(sys.stdout, "isatty", lambda: True)`; saída contém `"[" + "#" * 30 + "] 1/1"`.
- [ ] **Step 2: Run** esses dois testes — Expected: PASS (caracterização; registrar no ledger).
- [ ] **Step 3: Write the failing tests** do retorno de chamada: `test_organize_reports_progress` (dois arquivos → chamadas `[(1, 2), (2, 2)]`) e, em `test_undo.py`, `test_undo_reports_progress` (idem), importando de `sortsafe.organize` / `sortsafe.undo`.
- [ ] **Step 4: Run** — Expected: FAIL (`ModuleNotFoundError: sortsafe.organize` / `TypeError` de argumento).
- [ ] **Step 5: Implement.** Criar os módulos movendo o código (sem reescrever proteções), apagar `core.py` e `rules.py`, trocar `progress` por `on_progress`, mover `show_progress` para `cli.py`. Atualizar os testes: `git mv tests/test_core.py tests/test_organize.py`; imports; `monkeypatch.setattr(core, ...)` → `fs`; `core.shutil.copyfileobj` → `fs.shutil.copyfileobj`; remover `progress=False`. **Conferir com `git diff` que nenhuma linha `assert` mudou.**
- [ ] **Step 6: Run** os quatro comandos — Expected: PASS.
- [ ] **Step 7: Commit** — `git commit -m "Separa a casca em módulos por responsabilidade e remove core.py"`

---

### Task 5: Teste de arquitetura e funções curtas

**Files:**
- Create: `tests/test_architecture.py`
- Modify: `src/sortsafe/organize.py`, `src/sortsafe/undo.py` (e qualquer função acima do limite), `CLAUDE.md` (seção Arquitetura reescrita para a nova estrutura e regras de dependência), `README.md` ("Como funciona": diagrama e tabela de peças com os novos módulos; "Estrutura do projeto")

**Interfaces:**
- Consumes: estrutura da Task 4.

- [ ] **Step 1: Write the failing test** `tests/test_architecture.py`, lendo `src/sortsafe/**/*.py` com `ast`:
  - `test_domain_is_pure`: nenhum módulo de `domain/` importa `os`, `shutil`, `io`, `logging`, `tomllib`, `stat`, nem `sortsafe.<x>` com `<x>` fora de `domain`.
  - `test_shell_does_not_import_use_cases`: `fs`, `log`, `history`, `rules_file` não importam `sortsafe.organize`, `sortsafe.undo`, `sortsafe.cli`.
  - `test_use_cases_do_not_import_cli`: `organize`, `undo` não importam `sortsafe.cli`.
  - `test_no_imports_inside_functions`: nenhum `Import`/`ImportFrom` dentro de `FunctionDef` em `src/sortsafe`.
  - `test_functions_are_short`: todo `FunctionDef` em `src/sortsafe` tem `end_lineno - lineno + 1 <= 40`.
- [ ] **Step 2: Run** `uv run pytest tests/test_architecture.py -v` — Expected: FAIL em `test_functions_are_short` (pelo menos `organize`, `undo`, `RunRecorder.open`); os demais devem passar (se não passarem, corrigir os imports).
- [ ] **Step 3: Implement.** Quebrar as funções longas em passos com nome (ex.: `organize` → carregar regras e modo, executar um arquivo real, simular um arquivo, resumir; `undo` → devolver um arquivo, remover pastas criadas, marcar desfeita), mantendo a ordem das chamadas e os comentários de segurança junto do código. Atualizar CLAUDE.md e README.
- [ ] **Step 4: Run** os quatro comandos — Expected: PASS; `git diff` sem nenhuma linha `assert` alterada nos testes antigos.
- [ ] **Step 5: Commit** — `git commit -m "Garante as camadas com teste de arquitetura e encurta os casos de uso"`

---

### Task 6: Benchmark, linha de base e perfil

**Files:**
- Create: `scripts/benchmark.py`, `docs/superpowers/specs/2026-10-19-modernizacao-desempenho.md`
- Test: `tests/test_organize.py`

**Interfaces:**
- `scripts/benchmark.py [--files N=10000] [--repeat R=3] [--src CAMINHO_DO_SRC]`: cria num `tempfile.TemporaryDirectory` uma origem com N arquivos pequenos de extensões variadas (`.txt`, `.png`, `.pdf`, `.zip`, `.xyz`), define `XDG_STATE_HOME` temporário, insere `--src` no `sys.path` e mede com `time.perf_counter` o `organize` em dry-run e real (origem recriada a cada repetição); imprime a mediana de cada um e arquivos/s. Funciona contra o código antigo (`from sortsafe.core import ...`, `progress=False`) e o novo (`from sortsafe.organize import ...`), detectando qual existe. Opção `--profile` roda uma execução real sob `cProfile` e imprime as 15 funções com mais tempo acumulado.

- [ ] **Step 1: Write the characterization test** `test_symlink_in_source_uses_target_mtime`: na origem, `real.txt` fora dela com mtime 2020-05 e `link.txt -> real.txt` com o próprio link mais novo; modo híbrido; o resultado é `Documentos/2020/05/link.txt`, que é link. Run — Expected: PASS (registrar no ledger).
- [ ] **Step 2: Write** `scripts/benchmark.py`; sanity check com `--files 200 --repeat 1`.
- [ ] **Step 3: Measure** no Mac: (a) `main` anterior — `git worktree add <scratchpad>/base 68f7a8f` e `--src <scratchpad>/base/src`; (b) `HEAD`. Se (b) for mais de 5% mais lento que (a), investigar com `--profile` e corrigir antes de seguir. Remover o worktree ao final (`git worktree remove`).
- [ ] **Step 4: Profile** `HEAD` com `--profile` e registrar no documento de desempenho: máquina, números (a) e (b), as 15 funções e a lista de candidatas, com estimativa.
- [ ] **Step 5: Commit** — `git commit -m "Adiciona benchmark e registra a linha de base de desempenho"`

---

### Task 7: Otimizações candidatas (só com ganho ≥ 10%)

**Files:**
- Modify: conforme a candidata (provavelmente `src/sortsafe/fs.py`, `organize.py`)
- Modify: `docs/superpowers/specs/2026-10-19-modernizacao-desempenho.md`

- [ ] **Step 1: Para cada candidata do perfil**, em ordem de ganho estimado (ex.: listar com `os.scandir`/`Path.info` reaproveitando o `stat` da listagem para `is_file` e data — preservando que ambos **seguem** links da origem; evitar a dupla consulta `is_symlink`/`is_dir` em `make_real_dirs` trocando por um único `lstat` — preservando a recusa de link a cada pasta, sempre): implementar sem commit, rodar a suíte inteira (Expected: PASS, nenhuma asserção alterada), medir com o benchmark (`--repeat 5`).
- [ ] **Step 2: Decidir.** Ganho ≥ 10% na mediana do tempo real total → commit `git commit -m "Otimiza <o quê> (<ganho>% no benchmark)"`. Menor → descartar só essas alterações (`git restore <arquivos>`) e registrar no documento. Nenhuma otimização que dependa de pular a checagem de link de uma pasta já vista no lote.
- [ ] **Step 3: Finalizar o documento** com a tabela antes/depois e o que foi adotado ou descartado, com motivo. Se nada for adotado, o documento diz isso e por quê.
- [ ] **Step 4: Run** os quatro comandos — Expected: PASS.
- [ ] **Step 5: Commit** — `git commit -m "Registra o resultado da análise de desempenho"`

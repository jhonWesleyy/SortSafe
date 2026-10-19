# Regras personalizadas — Plano de implementação

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Permitir que um arquivo `sortsafe.toml` (passado com `--regras` ou encontrado em `<destino>/sortsafe.toml`) escolha a pasta de cada arquivo por nome/extensão, renomeie categorias embutidas e defina o modo padrão.

**Architecture:** Um módulo novo `rules.py` lê (com `tomllib`), valida e representa as regras num objeto imutável `Rules`, que sabe responder "em qual pasta vai este nome de arquivo". `organize` localiza as regras com `find_rules` antes de criar qualquer coisa, resolve o modo efetivo e passa as regras para `_target_for`. A CLI só ganha `--regras`, perde o padrão fixo de `--modo` e mostra a linha `Regras:`.

**Tech Stack:** Python 3.11+ (biblioteca padrão: `tomllib`, `fnmatch`, `unicodedata`, `os`, `stat`), uv, pytest, Ruff, Pyright estrito.

**Spec:** `docs/superpowers/specs/2026-10-19-regras-personalizadas-design.md`

## Global Constraints

- Python 3.11+; nenhuma dependência nova; Pyright estrito e Ruff (`line-length = 100`) sem erros em `src` e `tests`.
- Textos para o usuário, mensagens de log e docstrings em português; identificadores em inglês.
- Sem arquivo de regras, o comportamento e a saída de `sortsafe --origem ... --destino ... [--modo] [--dry-run]` não mudam (o modo padrão continua `hibrido`).
- Erros de regras são `OrganizerError` (código de saída `2`) e acontecem antes de criar o destino ou mover qualquer arquivo, inclusive em dry-run.
- Toda mensagem de regras inválidas começa com `Regras inválidas em <caminho>: ` seguido de `<local>: <motivo>`, onde `<local>` é `regra N` (a partir de 1), `pastas.<Chave>` ou o nome da chave do topo.
- Pastas de regras: separador `/`; relativas; sem componente vazio, `.`, `..` ou começando com `.`; sem caractere de categoria Unicode `Cc`.
- Nunca sobrescrever, nunca seguir links simbólicos no destino; as pastas continuam criadas por `make_real_dirs`.
- Cada task termina com `uv run pytest`, `uv run ruff check .`, `uv run ruff format --check .` e `uv run pyright` passando.

## Review Focus

1. Arquivo de regras que não é UTF-8 (ou TOML quebrado) precisa virar `OrganizerError` com o caminho, nunca traceback (Task 2: `test_invalid_utf8_rules_file_is_rejected`, `test_broken_toml_is_rejected`).
2. `versao = true` passa por `== 1` em Python; precisa ser recusado (Task 1: `test_boolean_version_is_rejected`).
3. Extensão composta e maiúsculas: `Backup.TAR.GZ` casa com `.tar.gz`, e um nome igual à própria extensão (`.tar.gz`) não casa (Task 1: `test_compound_extension_ignores_case`).
4. `<destino>/sortsafe.toml` que é FIFO ou pasta não pode travar nem estourar (Task 2: `test_rules_fifo_is_rejected`, `test_rules_directory_is_rejected`).
5. Regras inválidas em dry-run não podem nem criar o destino (Task 3: `test_invalid_rules_leave_destination_untouched`).

---

## File Structure

- Create `src/sortsafe/rules.py`: `RULES_FILE`, `MAX_RULES_SIZE`, `Rule`, `Rules`, `parse_rules`, `load_rules`, `find_rules`.
- Modify `src/sortsafe/core.py`: `OrganizerOptions.mode` opcional e novo `rules_path`; `RunSummary.rules`; `_target_for` usa as regras; `organize` resolve regras e modo.
- Modify `src/sortsafe/cli.py`: `--regras`, `--modo` sem padrão fixo, linha `Regras:`.
- Create `docs/exemplos/para.toml`, `docs/exemplos/johnny-decimal.toml`; modify `README.md`, `CLAUDE.md`.
- Tests: `tests/test_rules.py` (Tasks 1–2, 5), `tests/test_core.py` e `tests/test_undo.py` (Task 3), `tests/test_cli.py` (Task 4).

---

### Task 1: Validação e correspondência das regras (`parse_rules`)

**Files:**
- Create: `src/sortsafe/rules.py`
- Test: `tests/test_rules.py`

**Interfaces:**
- Consumes: `core.EXTENSION_TYPES`, `core.Mode`, `core.OrganizerError` (import de módulo; `core` vai importar `rules` só localmente, dentro de `organize`, como já faz com `history`).
- Produces:
  - `@dataclass(frozen=True) class Rule: folder: tuple[str, ...]; names: tuple[str, ...]; extensions: tuple[str, ...]` com `def matches(self, name: str) -> bool`.
  - `@dataclass(frozen=True) class Rules: path: Path; mode: Mode | None; folders: dict[str, tuple[str, ...]]; rules: tuple[Rule, ...]` com `def folder_for(self, name: str) -> tuple[str, ...]`.
  - `def parse_rules(data: dict[str, Any], path: Path) -> Rules` (levanta `OrganizerError`).

- [ ] **Step 1: Write the failing tests** em `tests/test_rules.py`, chamando `parse_rules(data, Path("/x/sortsafe.toml"))`:
  - `test_first_matching_rule_wins`: regras `[{"pasta": "A", "nome": "*fatura*"}, {"pasta": "B", "extensoes": ".pdf"}]`; `folder_for("Fatura-maio.PDF") == ("A",)`, `folder_for("x.pdf") == ("B",)`.
  - `test_name_and_extension_must_both_match`: regra `{"pasta": "F", "nome": ["*fatura*", "*boleto*"], "extensoes": [".pdf"]}`; `boleto.pdf` → `("F",)`; `boleto.txt` → `("Documentos",)`.
  - `test_compound_extension_ignores_case`: regra `.tar.gz` → `folder_for("Backup.TAR.GZ") == ("C",)`; `folder_for(".tar.gz")` não casa (cai em `("Outros",)`).
  - `test_builtin_category_can_be_renamed`: `{"versao": 1, "pastas": {"Imagens": "20-29 Mídia/21 Imagens", "Outros": "90 Outros"}}`; `foto.png` → `("20-29 Mídia", "21 Imagens")`, `x.xyz` → `("90 Outros",)`, `a.txt` → `("Documentos",)`.
  - `test_mode_is_optional`: sem `modo` → `rules.mode is None`; `"modo": "tipo"` → `Mode.TYPE`.
  - `test_invalid_rules_are_rejected`, parametrizado por `(data, trecho esperado na mensagem)`; todas as mensagens começam com `Regras inválidas em /x/sortsafe.toml: `:
    - sem `versao` → `"versao: obrigatória"`; `"versao": 2` → `"versao: só a versão 1 é aceita"`;
    - chave `"cor"` no topo → `"cor: chave desconhecida"`;
    - `"modo": "x"` → `"modo: use tipo, data ou hibrido"`;
    - `"pastas": {"Fotos": "A"}` → `"pastas.Fotos: categoria desconhecida"`;
    - regra sem `pasta` → `"regra 1: \"pasta\" é obrigatória"`;
    - regra só com `pasta` → `"regra 1: use \"nome\" e/ou \"extensoes\""`;
    - regra com chave `"dono"` → `"regra 1: chave desconhecida \"dono\""`;
    - `"extensoes": "pdf"` → `"regra 1: extensão deve começar com \".\""`;
    - `"nome": []` → `"regra 1: \"nome\" não pode ser vazio"`;
    - pastas `"/abs"`, `"a//b"`, `"a/"`, `"a/../b"`, `"./a"`, `".sortsafe"`, `"a/.oculta"`, `"a\nb"`, `""` → `"regra 1: \"pasta\" "` (o motivo exato fica a critério, mas cada caso precisa ser recusado).
  - `test_boolean_version_is_rejected`: `"versao": True` → `"versao: só a versão 1 é aceita"`.

- [ ] **Step 2: Run** `uv run pytest tests/test_rules.py -v` — Expected: FAIL (`ModuleNotFoundError: sortsafe.rules`).

- [ ] **Step 3: Implement `parse_rules` e as classes em `src/sortsafe/rules.py`.**
  - Chaves do topo: `versao`, `modo`, `pastas`, `regras`. `versao` exige `type(v) is int and v == 1`.
  - `nome`/`extensoes`: texto ou lista não vazia de textos não vazios; normalizar para tupla em `casefold`. Extensão: começa com `.`, tem mais de um caractere e não tem `/`.
  - `Rule.matches`: cada lista presente precisa ter um item que case; nome com `fnmatch.fnmatchcase(name.casefold(), pattern)`; extensão com `lowered.endswith(ext) and len(lowered) > len(ext)`.
  - `Rules.folder_for`: primeira regra que casar → `rule.folder`; senão categoria `EXTENSION_TYPES.get(Path(name).suffix.lower(), "Outros")` → `folders.get(categoria, (categoria,))`.
  - Categorias aceitas em `pastas`: `set(EXTENSION_TYPES.values()) | {"Outros"}`.

- [ ] **Step 4: Run** `uv run pytest tests/test_rules.py -v` — Expected: PASS. Depois os quatro comandos do Global Constraints.

- [ ] **Step 5: Commit** — `git add src/sortsafe/rules.py tests/test_rules.py && git commit -m "Adiciona a validação das regras personalizadas"`

---

### Task 2: Leitura do arquivo (`load_rules`, `find_rules`)

**Files:**
- Modify: `src/sortsafe/rules.py`
- Test: `tests/test_rules.py`

**Interfaces:**
- Consumes: `parse_rules` (Task 1).
- Produces:
  - `RULES_FILE = "sortsafe.toml"`, `MAX_RULES_SIZE = 1024 * 1024`.
  - `def load_rules(path: Path, *, follow_symlinks: bool) -> Rules`.
  - `def find_rules(destination: Path, explicit: Path | None) -> Rules | None` — `destination` já resolvido; com `explicit`, carrega `explicit.expanduser().resolve()` seguindo links; senão carrega `destination / RULES_FILE` sem seguir links se `os.path.lexists`; senão `None`.

- [ ] **Step 1: Write the failing tests:**
  - `test_find_rules_uses_destination_file`: grava `versao = 1` em `tmp_path / "sortsafe.toml"`; `find_rules(tmp_path, None).path == tmp_path / "sortsafe.toml"`.
  - `test_find_rules_without_file_returns_none`.
  - `test_explicit_rules_win_over_destination`: arquivo no destino com `modo = "data"`, explícito com `modo = "tipo"` → `mode is Mode.TYPE`.
  - `test_missing_explicit_rules_are_rejected` → `OrganizerError` com `"Arquivo de regras não encontrado:"`.
  - `test_destination_rules_symlink_is_rejected`: `sortsafe.toml` como link para arquivo válido → `OrganizerError` com `"link simbólico"`; o mesmo link passado como `explicit` é aceito.
  - `test_rules_directory_is_rejected` e `test_rules_fifo_is_rejected` (`os.mkfifo`) → `OrganizerError` com `"não é um arquivo comum"`, sem travar.
  - `test_large_rules_file_is_rejected`: `MAX_RULES_SIZE + 1` bytes → `"maior que 1 MiB"`.
  - `test_invalid_utf8_rules_file_is_rejected` (`b"\xff"`) e `test_broken_toml_is_rejected` (`"versao = "`) → mensagem começa com `Regras inválidas em <caminho>: `.

- [ ] **Step 2: Run** `uv run pytest tests/test_rules.py -v` — Expected: FAIL nos testes novos (`ImportError`).

- [ ] **Step 3: Implement.** Abrir com `os.open(path, O_RDONLY | O_NONBLOCK | (0 if follow_symlinks else O_NOFOLLOW))`; `ELOOP` → link simbólico; `FileNotFoundError` → não encontrado; `fstat` + `S_ISREG`; ler até `MAX_RULES_SIZE + 1` bytes; `tomllib.loads(raw.decode("utf-8"))`, convertendo `UnicodeDecodeError`/`TOMLDecodeError` em `OrganizerError`. Outros `OSError` sobem como estão (a CLI já os trata com código 2).

- [ ] **Step 4: Run** os testes e os quatro comandos — Expected: PASS.

- [ ] **Step 5: Commit** — `git commit -m "Lê o arquivo de regras sem seguir links no destino"`

---

### Task 3: Regras na organização

**Files:**
- Modify: `src/sortsafe/core.py` (`OrganizerOptions`, `RunSummary`, `_target_for`, `organize`)
- Test: `tests/test_core.py`, `tests/test_undo.py`

**Interfaces:**
- Consumes: `find_rules`, `Rules.folder_for`, `Rules.mode`, `Rules.path` (Tasks 1–2).
- Produces:
  - `OrganizerOptions(source, destination, mode: Mode | None, dry_run: bool = False, rules_path: Path | None = None)` — chamadas posicionais existentes continuam válidas.
  - `RunSummary(..., rules: Path | None = None)` — caminho das regras usadas.

- [ ] **Step 1: Write the failing tests** em `tests/test_core.py`:
  - `test_rules_choose_folder_in_type_and_hybrid_modes`: `<destino>/sortsafe.toml` com regra `pasta = "Finanças/Faturas"`, `nome = "*fatura*"`; em `Mode.TYPE`, `fatura.pdf` vai para `Finanças/Faturas/fatura.pdf`; em `Mode.HYBRID` (outro destino, mtime fixado com `_set_mtime(…, 2024, 3)`) para `Finanças/Faturas/2024/03/fatura.pdf`; `summary.rules` é o caminho do arquivo.
  - `test_mode_precedence`: arquivo com `modo = "tipo"`; `mode=None` → `Documentos/a.txt`; `mode=Mode.HYBRID` → `Documentos/AAAA/MM/a.txt`; sem arquivo e `mode=None` → híbrido.
  - `test_explicit_rules_with_date_mode_are_rejected`: `rules_path` + `Mode.DATE` → `OrganizerError` com `"As regras não se aplicam ao modo data."`, nada movido.
  - `test_destination_rules_are_ignored_in_date_mode`: arquivo no destino + `Mode.DATE` → organiza por data, `summary.rules is None`, log contém `"Regras de"` e `"ignoradas no modo data"`.
  - `test_invalid_rules_leave_destination_untouched`: `rules_path` para arquivo inválido, `dry_run=True`, destino inexistente → `OrganizerError` e `not destination.exists()`.
  - `test_log_records_rules`: o log contém `regras=<caminho>`; sem regras, `regras=nenhuma`.
  - Em `tests/test_undo.py`, `test_undo_after_run_with_rules`: organiza com regra para `A/B`, desfaz, o arquivo volta à origem e `A/` não existe mais.

- [ ] **Step 2: Run** `uv run pytest tests/test_core.py tests/test_undo.py -v` — Expected: FAIL nos novos.

- [ ] **Step 3: Implement.**
  - `organize`: depois de `validate_paths` e antes de `destination.mkdir`, `rules = find_rules(destination, options.rules_path)`; `mode = options.mode or (rules.mode if rules else None) or Mode.HYBRID`; se `mode is Mode.DATE and rules`: com `options.rules_path` levanta o erro acima; senão guarda o caminho para logar `"Regras de %s ignoradas no modo data."` e usa `rules = None`. Usar `mode` (efetivo) no `RunRecorder`, no log e em `_target_for`.
  - Linha `Início:` ganha ` regras=%s` (caminho ou `nenhuma`).
  - `_target_for(path, destination, mode, rules: Rules | None)`: categoria = `rules.folder_for(path.name)` se houver regras, senão `(_category(path),)`; o resto igual.
  - `Rules` só como anotação: `if TYPE_CHECKING: from sortsafe.rules import Rules`.

- [ ] **Step 4: Run** todos os testes e os quatro comandos — Expected: PASS (os testes antigos continuam passando sem mudança).

- [ ] **Step 5: Commit** — `git commit -m "Aplica as regras personalizadas na organização"`

---

### Task 4: CLI

**Files:**
- Modify: `src/sortsafe/cli.py`
- Test: `tests/test_cli.py`

**Interfaces:**
- Consumes: `OrganizerOptions(..., rules_path=...)`, `RunSummary.rules` (Task 3).
- Produces: opção `--regras ARQUIVO`; `--modo` com `default=None`.

- [ ] **Step 1: Write the failing tests:**
  - `test_cli_rules_option_and_summary_line`: `--regras <arquivo> --modo tipo`; código `0`; saída contém `f"Regras: {arquivo.resolve()}"` antes da linha `Log:`; o arquivo foi para a pasta da regra.
  - `test_cli_invalid_rules_exit_2`: arquivo inválido → código `2` e `stderr` começa com `Erro: Regras inválidas em`.
  - `test_cli_without_rules_has_no_rules_line`: execução normal não imprime `Regras:`.
  - Atualizar `test_help_explains_each_mode`: espera `"hibrido: Categoria/AAAA/MM/ (padrão, se as regras não definirem outro)"` e `"--regras"`.

- [ ] **Step 2: Run** `uv run pytest tests/test_cli.py -v` — Expected: FAIL nos novos.

- [ ] **Step 3: Implement.** `--regras` (`type=Path`, ajuda: `"Arquivo de regras (TOML); padrão: sortsafe.toml no destino, se existir."`); `--modo` sem padrão e ajuda com o texto acima; `Mode(args.modo) if args.modo else None`; imprimir `f"Regras: {printable(summary.rules)}"` quando houver.

- [ ] **Step 4: Run** todos os testes e os quatro comandos — Expected: PASS.

- [ ] **Step 5: Commit** — `git commit -m "Adiciona a opção --regras à CLI"`

---

### Task 5: Exemplos e documentação

**Files:**
- Create: `docs/exemplos/para.toml`, `docs/exemplos/johnny-decimal.toml`
- Modify: `README.md` (nova seção "Regras personalizadas" depois de "Categorias de arquivo", sumário, uso de `--regras`, garantia de que regras só escolhem subpastas do destino), `CLAUDE.md` (arquitetura: `rules.py`, fluxo de `organize`, precedência do modo)
- Test: `tests/test_rules.py`

**Interfaces:**
- Consumes: `load_rules` (Task 2).

- [ ] **Step 1: Write the failing test** `test_examples_are_valid`: para cada `docs/exemplos/*.toml` (caminho relativo à raiz do repositório, a partir de `Path(__file__).parent.parent`), `load_rules(path, follow_symlinks=False)` não levanta e o arquivo tem ao menos uma regra; a lista de exemplos tem exatamente `{"para.toml", "johnny-decimal.toml"}`.

- [ ] **Step 2: Run** `uv run pytest tests/test_rules.py::test_examples_are_valid -v` — Expected: FAIL.

- [ ] **Step 3: Write the examples** comentados em português. PARA: `1 Projetos`, `2 Áreas`, `3 Recursos`, `4 Arquivo` (categorias embutidas renomeadas para dentro de `3 Recursos/...`, `Outros` para `4 Arquivo`), com `modo = "tipo"`. Johnny.Decimal: áreas `10-19`, `20-29`... com categorias `11`, `21`..., `modo = "tipo"`, regra de faturas como exemplo. Depois README e CLAUDE.md.

- [ ] **Step 4: Run** todos os testes e os quatro comandos — Expected: PASS. Conferir manualmente, com `XDG_STATE_HOME` no scratchpad, `uv run sortsafe --origem <tmp> --destino <tmp> --regras docs/exemplos/johnny-decimal.toml --dry-run`.

- [ ] **Step 5: Commit** — `git commit -m "Documenta as regras personalizadas com exemplos de PARA e Johnny.Decimal"`

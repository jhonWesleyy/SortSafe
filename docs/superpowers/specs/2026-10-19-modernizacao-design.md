# Design: Python 3.14, núcleo puro e medição de desempenho

Data: 2026-10-19 · Status: aprovado em 2026-10-19

## Intenção

O SortSafe cresceu em duas funcionalidades (desfazer e regras personalizadas) e hoje tem ~1.100 linhas em `src/`, com `core.py` misturando decisão (para onde cada arquivo vai), disco (mover, criar pastas) e log, e uma dependência circular entre `core`, `history` e `rules` resolvida com imports dentro de `organize`. O usuário quer o projeto na versão mais recente do Python, com código e arquitetura limpos e, se valer a pena, mais rápido.

Avaliação feita com o usuário: **Clean Architecture completa (portas, adaptadores, raiz de composição) não compensa agora** — uma interface só (CLI), nada a trocar, e as garantias de segurança dependem da ordem exata das chamadas ao sistema, que ficaria espalhada atrás de abstrações. O usuário escolheu a versão reduzida, em três etapas, nesta ordem:

1. **Python 3.14** como mínimo, pronto para migrar ao 3.15.
2. **Núcleo funcional, casca imperativa**: lógica pura num pacote de domínio sem disco; disco, log, histórico e TOML em módulos separados por responsabilidade.
3. **Medição de desempenho**, otimizando só se a medição mostrar ganho real.

## Objetivos

- Mínimo Python 3.14; código, lint e tipos alinhados ao 3.14; CI avisando cedo se algo quebra no 3.15.
- Um pacote `sortsafe.domain` que não toca no disco e é testado sem criar arquivos.
- Sem dependência circular e sem imports dentro de funções.
- Cada módulo da casca com uma responsabilidade clara; casos de uso (`organize`, `undo`) curtos, legíveis como uma sequência de passos.
- Números de desempenho medidos e registrados, com decisão explícita de otimizar ou não.

## Não objetivos

- Portas/adaptadores com `Protocol` para coisas que têm uma implementação só, injeção de dependências, raiz de composição.
- Recursos que só existem no 3.15 (ex.: `lazy import`).
- Novas funcionalidades, Windows, mudanças de formato de arquivos.
- Otimizar por palpite.

## Antiobjetivos (seria um fracasso mesmo que "funcionasse")

- **Qualquer mudança de comportamento visível**: mesma saída da CLI, mesmos códigos de saída, mesmas mensagens de erro, mesmas linhas no `sortsafe.log`, mesmo formato do registro `.jsonl` e do índice (registros gravados antes da refatoração continuam desfazíveis).
- Enfraquecer qualquer garantia de CLAUDE.md (sem sobrescrever, sem seguir links no destino, desfazer só com registros válidos e privados, regras só escolhem subpastas do destino, etc.).
- Trocar código pequeno e auditável por indireção: as proteções de cada operação de disco continuam juntas, num lugar só, legíveis de cima a baixo.
- Dependências novas em tempo de execução.

## Etapa 1 — Python 3.14

- `pyproject.toml`: `requires-python = ">=3.14"`; Ruff `target-version = "py314"`; Pyright `pythonVersion = "3.14"`; `uv.lock` regenerado.
- Remover `from __future__ import annotations` de todos os módulos (o 3.14 já avalia anotações de forma adiada, PEP 649/749). Aplicar as correções automáticas que o Ruff passar a sugerir com `py314` (regras `UP`), revisadas uma a uma.
- CI: matriz Ubuntu 3.14 e macOS 3.14 (bloqueantes) e Ubuntu **3.15** com pré-lançamentos permitidos, **não bloqueante** (`continue-on-error`), até o 3.15.0 final sair; atualizar `astral-sh/setup-uv` para a versão principal atual (resolve o aviso de Node 20 descontinuado). Comentário no workflow explicando a linha do 3.15.
- README/CLAUDE.md: requisito "Python 3.14+".
- Prontidão para o 3.15: nada de API removida no 3.15 (o CI de aviso mostra); toda leitura/escrita de texto continua com `encoding` explícito (no 3.15 o UTF-8 vira padrão, PEP 686, e o código não deve depender de nenhum dos dois comportamentos).

## Etapa 2 — Núcleo puro e casca

### Estrutura

```
src/sortsafe/
  domain/            # puro: sem os, shutil, io, logging, tomllib, sem chamadas ao disco
    errors.py        # OrganizerError, NothingToUndoError
    categories.py    # Mode, EXTENSION_TYPES, categoria por nome
    rules.py         # Rule, Rules, parse_rules (recebe dict já lido)
    planning.py      # pasta-alvo de um arquivo (nome, data de modificação, modo, regras); nomes candidatos "nome (n).ext"
    records.py       # formato do registro: id da execução, linhas do registro, validação de um registro lido (RunRecord)
  fs.py              # operações seguras: listar a origem, criar pastas recusando links, mover sem sobrescrever, conferir pastas reais
  log.py             # sortsafe.log sem seguir links; printable
  history.py         # gravação (RunRecorder) e leitura do registro e do índice em disco, usando domain.records
  rules_file.py      # localizar e ler o sortsafe.toml sem seguir links, usando domain.rules
  organize.py        # caso de uso organizar: OrganizerOptions, RunSummary, organize
  undo.py            # caso de uso desfazer: UndoSummary, undo
  cli.py             # argumentos, perguntas, barra de progresso, saída, códigos de saída
```

### Regras de dependência

- `domain` não importa nada de fora de `domain` dentro do pacote e não importa `os`, `shutil`, `io`, `logging`, `tomllib`, `stat`. Pode usar `pathlib` só como valor (montar e comparar caminhos), nunca para consultar o disco.
- Casca (`fs`, `log`, `history`, `rules_file`) importa de `domain`, nunca de `organize`/`undo`/`cli`.
- Casos de uso (`organize`, `undo`) importam de `domain` e da casca, nunca de `cli`.
- `cli` importa dos casos de uso (e de `domain` para tipos/erros).
- Um teste de arquitetura (`tests/test_architecture.py`) lê o código com `ast` e falha se alguma dessas regras for violada.

### Mudanças de interface interna (decisão minha)

- `sortsafe.core` deixa de existir; não há uso externo (pacote só de linha de comando).
- `organize(options, *, progress=True)` e `undo(destination, *, dry_run=False, progress=True)` trocam o booleano por um retorno de chamada opcional: `on_progress: Callable[[int, int], None] | None = None`. A barra de progresso (`show_progress`) passa para `cli.py`, que a passa só quando `stdout` é terminal. Isso tira `print` dos casos de uso.
- Os testes existentes são **mantidos**: só mudam imports, alvos de `monkeypatch` (ex.: `core.move_without_overwrite` → `fs.move_without_overwrite`) e `progress=False` → omitido. **Nenhuma asserção muda**; essa é a prova de que o comportamento ficou igual. Testes novos de domínio, sem disco, entram em `tests/domain/`.

### Código limpo

- `organize` e `undo` viram sequências curtas de passos com nomes (ex.: carregar regras e modo, listar, planejar, executar um arquivo, resumir); nenhuma função com mais de ~40 linhas.
- Nomes em inglês no código, textos em português, densidade de comentários atual (comentários explicam o porquê, especialmente as proteções de segurança).
- Os comentários de segurança existentes acompanham o código que protegem.

## Etapa 3 — Desempenho

- Script `scripts/benchmark.py` (fora do pacote e do CI) que cria uma origem com **10.000 arquivos pequenos** num diretório temporário e mede, com `time.perf_counter`, `organize` real e em dry-run (mesmo disco), com `XDG_STATE_HOME` temporário; imprime tempo total e arquivos/s. Perfil com `cProfile` para ver onde o tempo vai.
- Candidatos conhecidos, a confirmar pela medição: cada arquivo é consultado várias vezes (`is_file`, `stat` para a data, `lexists` por nome candidato, `is_symlink`/`is_dir` por pasta já existente). `os.scandir` (ou `Path.info`, novo no 3.14) pode reaproveitar a listagem; pastas já conferidas no lote podem não ser conferidas de novo **somente se** isso não abrir brecha (uma pasta trocada por link no meio do lote ainda precisa ser recusada — se não houver como garantir, não se otimiza).
- **Linha de base e máquina (decisão minha)**: o script é escrito na etapa 3, mas roda contra qualquer commit. Mede-se em três pontos: o `main` de antes da refatoração (`68f7a8f`), o fim da etapa 2 e cada otimização candidata. Se a etapa 2 ficar mais de 5% mais lenta que o `main` anterior, isso é investigado antes de qualquer otimização. As medições valem no Mac do usuário (macOS/APFS), onde o SortSafe é usado; o Linux não entra no critério.
- **Critério**: uma otimização só entra se reduzir o tempo total em **pelo menos 10%** no benchmark e não mudar comportamento (mesmos testes passando, sem asserções alteradas). Atenção a semânticas atuais: `is_file()` e `stat()` seguem links da origem (um link para arquivo é organizado, como link, com a data do alvo); isso deve ser preservado.
- Resultado registrado em `docs/superpowers/specs/2026-10-19-modernizacao-desempenho.md`: números antes/depois, perfil resumido e o que foi adotado ou descartado, com o motivo.

## Restrições

- Pyright estrito, Ruff (`line-length = 100`), pytest; sem dependências novas de execução.
- Cada etapa termina com toda a suíte verde e pode ser revisada sozinha; as três vão no mesmo branch, em commits separados por etapa.
- CLAUDE.md (arquitetura e comandos) e README (requisitos, "Como funciona", "Estrutura do projeto") atualizados.

## Deixado para quem implementar

- Divisão fina de funções dentro de cada módulo e nomes internos.
- Se `printable` fica em `log.py` ou num módulo de texto próprio.
- Como o teste de arquitetura expressa as regras (lista de imports proibidos por pacote é suficiente).
- Detalhes do script de benchmark (formato da saída, número de repetições).

## Decisões tomadas por mim (Claude), para revisão

- Estrutura de módulos e nomes acima (`domain/`, `fs`, `log`, `history`, `rules_file`, `organize`, `undo`).
- Remover `sortsafe.core` sem camada de compatibilidade.
- Progresso por retorno de chamada, com a barra na CLI.
- CI do 3.15 não bloqueante até o lançamento final; `setup-uv` atualizado junto.
- Benchmark com 10.000 arquivos e limiar de 10% para adotar otimização, medido no Mac contra o `main` anterior (`68f7a8f`), o fim da etapa 2 e cada candidata.
- Testes antigos com asserções intocadas como critério de "nada mudou".

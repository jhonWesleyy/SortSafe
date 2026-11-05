<div align="center">

# 🗂️ SortSafe

**Organizador de arquivos em linha de comando: uma CLI em Python que transforma pastas bagunçadas — como `Downloads` — em uma estrutura organizada por tipo e data, sem nunca sobrescrever ou perder um arquivo.**

[![CI](https://github.com/jhonWesleyy/SortSafe/actions/workflows/ci.yml/badge.svg)](https://github.com/jhonWesleyy/SortSafe/actions/workflows/ci.yml)
[![Python 3.14+](https://img.shields.io/badge/python-3.14%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Licença MIT](https://img.shields.io/badge/licen%C3%A7a-MIT-green)](LICENSE)
[![uv](https://img.shields.io/badge/gerenciado%20com-uv-DE5FE9)](https://docs.astral.sh/uv/)
[![Ruff](https://img.shields.io/badge/lint-ruff-D7FF64?logo=ruff&logoColor=black)](https://docs.astral.sh/ruff/)
[![Pyright estrito](https://img.shields.io/badge/tipagem-pyright%20estrito-blue)](https://microsoft.github.io/pyright/)
[![Cobertura 96%](https://img.shields.io/badge/cobertura-96%25-brightgreen)](#desenvolvimento)
[![Sem dependências](https://img.shields.io/badge/depend%C3%AAncias-nenhuma-brightgreen)](pyproject.toml)

</div>

---

## Sumário

- [Visão geral](#visão-geral)
- [Antes e depois](#antes-e-depois)
- [Instalação](#instalação)
- [Uso](#uso)
- [Modos de organização](#modos-de-organização)
- [Categorias de arquivo](#categorias-de-arquivo)
- [Regras personalizadas](#regras-personalizadas)
- [Desfazer uma organização](#desfazer-uma-organização)
- [Garantias de segurança](#garantias-de-segurança)
- [Log de execução](#log-de-execução)
- [Códigos de saída](#códigos-de-saída)
- [Como funciona](#como-funciona)
- [Estrutura do projeto](#estrutura-do-projeto)
- [Desenvolvimento](#desenvolvimento)
- [Limitações conhecidas](#limitações-conhecidas)
- [Licença](#licença)

## Visão geral

O **SortSafe** pega os arquivos que estão **diretamente** dentro de uma pasta de origem e os move para uma pasta de destino, criando subpastas automaticamente de acordo com o modo escolhido:

- **por tipo** — `Imagens/`, `Documentos/`, `Planilhas/`...
- **por data** — `2024/03/`, `2025/01/`...
- **híbrido** (padrão) — `Imagens/2024/03/`, `Documentos/2025/01/`...

Ele foi pensado para ser **seguro por padrão**: tem modo de simulação, não entra em subpastas, ignora arquivos ocultos, recusa configurações perigosas e resolve colisões de nome sem jamais substituir um arquivo que já existe.

### Recursos

| | |
|---|---|
| 🧭 **Três modos** | Organize por tipo, por ano/mês ou pelos dois combinados |
| 🔍 **Simulação (`--dry-run`)** | Veja exatamente o que aconteceria, sem mover nada |
| ↩️ **Desfazer** | `sortsafe desfazer` devolve os arquivos para onde estavam, uma execução por vez |
| 🛡️ **Nunca sobrescreve** | Colisões viram `arquivo (1).ext`, `arquivo (2).ext`... — com garantia atômica |
| 📝 **Log persistente** | Toda execução fica registrada em `sortsafe.log` no destino |
| 💬 **Modo interativo** | Se você omitir os caminhos, o programa pergunta |
| 📦 **Zero dependências** | Apenas a biblioteca padrão do Python |

## Antes e depois

Uma pasta `Downloads` típica:

```text
Downloads/
├── .DS_Store
├── apresentacao.pptx
├── backup.zip
├── contrato.pdf
├── ferias.jpg
├── instalador.dmg
├── musica.mp3
├── orcamento.xlsx
└── projetos-antigos/
    └── notas.txt
```

Depois de `sortsafe --origem Downloads --destino Organizados` (modo híbrido):

```text
Organizados/
├── Apresentacoes/2024/11/apresentacao.pptx
├── Audio/2025/01/musica.mp3
├── Compactados/2025/01/backup.zip
├── Documentos/2024/03/contrato.pdf
├── Imagens/2024/03/ferias.jpg
├── Instaladores/2025/01/instalador.dmg
├── Planilhas/2024/11/orcamento.xlsx
├── .sortsafe/         ← registro usado pelo desfazer
└── sortsafe.log
```

E o que **ficou** na origem:

```text
Downloads/
├── .DS_Store          ← arquivos ocultos são ignorados
└── projetos-antigos/  ← subpastas não são tocadas
    └── notas.txt
```

```text
$ sortsafe --origem Downloads --destino Organizados
[##############################] 7/7
Concluído: 7 arquivos, 7 movidos, 0 falhas.
Log: /caminho/para/Organizados/sortsafe.log
```

## Instalação

### Requisitos

- [Python 3.14](https://www.python.org/downloads/) ou superior
- [uv](https://docs.astral.sh/uv/getting-started/installation/)

### Como comando global, sem clonar (recomendado para uso)

```bash
uv tool install git+https://github.com/jhonWesleyy/SortSafe
```

Isso instala a versão mais recente da `main`. Para fixar uma versão lançada, indique a tag:

```bash
uv tool install git+https://github.com/jhonWesleyy/SortSafe@v0.3.0
```

Também é possível instalar a partir de um clone local:

```bash
git clone https://github.com/jhonWesleyy/SortSafe.git
cd SortSafe
uv tool install .
```

O comando `sortsafe` passa a funcionar em qualquer pasta do terminal. Se o `uv` avisar que a pasta de ferramentas não está no `PATH`, rode `uv tool update-shell` e abra um novo terminal.

Para desinstalar: `uv tool uninstall sortsafe`.

### Dentro do projeto (para desenvolvimento)

```bash
git clone https://github.com/jhonWesleyy/SortSafe.git
cd SortSafe
uv sync --all-groups
uv run sortsafe --help
```

Nesse caso, prefixe os comandos com `uv run` (ex.: `uv run sortsafe --dry-run`).

## Uso

```text
sortsafe [--origem ORIGEM] [--destino DESTINO] [--modo {tipo,data,hibrido}] [--regras ARQUIVO] [--dry-run]
```

| Opção | Descrição | Padrão |
|---|---|---|
| `--origem PASTA` | Pasta cujos arquivos serão organizados | perguntado no terminal |
| `--destino PASTA` | Pasta onde a estrutura organizada será criada (criada se não existir) | perguntado no terminal |
| `--modo MODO` | `tipo`, `data` ou `hibrido` | o das [regras](#regras-personalizadas), ou `hibrido` |
| `--regras ARQUIVO` | Arquivo de [regras personalizadas](#regras-personalizadas) | `sortsafe.toml` no destino, se existir |
| `--dry-run` | Simula: mostra e registra no log, mas não move nada | desativado |
| `--version` | Mostra a versão | |
| `desfazer` | Subcomando que reverte a última organização (veja [Desfazer](#desfazer-uma-organização)) | |
| `-h`, `--help` | Mostra a ajuda | |

### Exemplos

**1. Sempre comece simulando** — confira o resultado no log antes de mover qualquer coisa:

```bash
sortsafe --origem ~/Downloads --destino ~/Organizados --dry-run
```

**2. Execute de verdade** quando estiver satisfeito:

```bash
sortsafe --origem ~/Downloads --destino ~/Organizados
```

**3. Organize fotos apenas por data:**

```bash
sortsafe --origem ~/Desktop/fotos-celular --destino ~/Fotos --modo data
```

**4. Modo interativo** — omita os caminhos e o programa pergunta:

```text
$ sortsafe --modo tipo
Pasta de origem: ~/Downloads
Pasta de destino: ~/Organizados
```

Caminhos com `~` são expandidos. Deixar a resposta em branco gera um erro (o programa não assume a pasta atual), e `Ctrl+C` ou `Ctrl+D` cancela com segurança antes de qualquer arquivo ser movido.

## Modos de organização

| Modo | Estrutura criada | Exemplo para `ferias.jpg` modificado em março de 2024 |
|---|---|---|
| `tipo` | `Categoria/` | `Imagens/ferias.jpg` |
| `data` | `AAAA/MM/` | `2024/03/ferias.jpg` |
| `hibrido` *(padrão)* | `Categoria/AAAA/MM/` | `Imagens/2024/03/ferias.jpg` |

A data usada é a da **última modificação** do arquivo (`mtime`), no fuso horário local.

## Categorias de arquivo

A categoria é definida pela extensão, sem diferenciar maiúsculas de minúsculas (`FOTO.PNG` vai para `Imagens`). Extensões compostas como `.tar.gz` são reconhecidas pelo fim do nome antes do último sufixo (`BACKUP.TAR.GZ` vai para `Compactados`).

| Categoria | Extensões |
|---|---|
| `Imagens` | `.jpg` `.jpeg` `.png` `.gif` `.webp` `.bmp` `.svg` `.heic` `.heif` `.tif` `.tiff` |
| `Documentos` | `.pdf` `.doc` `.docx` `.odt` `.txt` `.rtf` `.md` `.epub` `.pages` |
| `Planilhas` | `.xls` `.xlsx` `.csv` `.ods` `.numbers` |
| `Apresentacoes` | `.ppt` `.pptx` `.odp` `.key` |
| `Videos` | `.mp4` `.mkv` `.mov` `.avi` `.webm` `.m4v` |
| `Audio` | `.mp3` `.wav` `.flac` `.m4a` `.aac` `.ogg` `.opus` |
| `Compactados` | `.zip` `.rar` `.7z` `.tar` `.gz` `.bz2` `.xz` `.tgz` `.tar.gz` `.tar.bz2` `.tar.xz` |
| `Instaladores` | `.dmg` `.pkg` `.exe` `.msi` `.deb` `.rpm` `.appimage` |
| `Outros` | qualquer outra extensão, ou arquivos sem extensão |

Para mudar o nome dessas pastas ou criar as suas, use as [regras personalizadas](#regras-personalizadas).

## Regras personalizadas

Um arquivo `sortsafe.toml` diz para qual pasta do destino vai cada arquivo, por nome ou extensão. Ele é procurado assim:

1. o arquivo passado com `--regras ARQUIVO` (se ele estiver na própria origem, fica lá e não é organizado);
2. senão, `sortsafe.toml` dentro do destino — assim as regras ficam junto da pasta organizada e valem sempre que ela for o destino;
3. senão, nenhuma regra (as categorias acima).

```toml
versao = 1               # obrigatória
modo = "tipo"            # opcional: tipo ou hibrido; --modo tem prioridade

# Regras em ordem: a primeira que servir decide a pasta.
[[regras]]
pasta = "Finanças/Faturas"
nome = ["*fatura*", "*boleto*"]   # padrões de nome (* e ?), sem diferenciar maiúsculas
extensoes = [".pdf"]              # com nome e extensões, o arquivo precisa atender aos dois

[[regras]]
pasta = "Livros"
extensoes = [".epub", ".mobi"]    # extensões compostas como .tar.gz também funcionam

# Renomeia as categorias embutidas, inclusive Outros (opcional).
[pastas]
Imagens = "Mídia/Imagens"
Outros = "Diversos"
```

Arquivos que não casam com nenhuma regra vão para a categoria embutida (com o nome de `[pastas]`, se houver). A pasta escolhida ocupa o lugar da categoria: no modo `tipo` fica `Finanças/Faturas/fatura.pdf`, no `hibrido` `Finanças/Faturas/2024/03/fatura.pdf`. O modo `data` não usa categorias, então as regras não valem nele (o arquivo não pode escolher `modo = "data"`; com `--regras` e `--modo data`, é erro; o `sortsafe.toml` do destino com `--modo data` na linha de comando é ignorado e o log avisa).

Há exemplos prontos para dois métodos conhecidos: [PARA](docs/exemplos/para.toml) e [Johnny.Decimal](docs/exemplos/johnny-decimal.toml). Copie um deles para `<destino>/sortsafe.toml`, adapte e rode com `--dry-run` para conferir: qualquer erro no arquivo (chave desconhecida, pasta inválida...) recusa a execução antes de mover ou criar qualquer coisa, com uma mensagem que diz a regra e o motivo.

## Desfazer uma organização

Não gostou do resultado? Devolva os arquivos para a origem:

```text
$ sortsafe desfazer --destino ~/Organizados
Desfeito: 7 arquivos devolvidos, 0 não encontrados, 0 falhas.
Origem: /Users/voce/Downloads
Log: /Users/voce/Organizados/sortsafe.log
```

| Opção | Descrição | Padrão |
|---|---|---|
| `--destino PASTA` | Pasta de destino da organização a desfazer | perguntado no terminal |
| `--dry-run` | Mostra e registra no log o que seria devolvido, sem mover nada | desativado |

Como funciona:

- **Funciona como uma pilha.** Cada `sortsafe desfazer` reverte a organização mais recente ainda não desfeita naquele destino; repetir o comando volta mais um passo. Quando não há mais nada, a resposta é `Nada para desfazer em ...`.
- **Nunca sobrescreve.** Se já existir um arquivo com o mesmo nome na origem, o devolvido vira `contrato (1).pdf`.
- **Arquivos que sumiram são pulados.** Se você apagou, moveu ou renomeou um arquivo no destino depois de organizar, ele é listado como `Não encontrado` e os demais são devolvidos normalmente. Arquivos **editados** depois de organizados são devolvidos com o conteúdo novo.
- **Pastas vazias são removidas** apenas se foram criadas por aquela organização; pastas que já existiam no destino ficam.
- **Origem apagada?** Ela é recriada.
- **Organizações interrompidas** (Ctrl+C, queda de energia) também podem ser desfeitas no que chegou a ser movido.

Cada organização real grava um registro em `<destino>/.sortsafe/execucoes/` (simulações e execuções sem nenhum arquivo movido não gravam). Organizações feitas com versões anteriores a este recurso não têm registro e não podem ser desfeitas. Como o desfazer também confere cada execução num índice guardado na sua conta (`~/.local/state/sortsafe/`), só é possível desfazer organizações feitas **por você, neste computador**.

> **Dica:** como na organização, rode primeiro com `--dry-run` para conferir para onde cada arquivo vai voltar.

## Garantias de segurança

Mover arquivos é uma operação que não perdoa erros. Estas são as regras que o SortSafe segue — todas cobertas por testes automatizados:

1. **Nunca sobrescreve um arquivo.** Se `Imagens/foto.png` já existe, o novo arquivo vira `Imagens/foto (1).png`, depois `(2)`, e assim por diante. A criação do arquivo de destino é **atômica**: mesmo que outro programa crie um arquivo com o mesmo nome no meio da execução, ele é preservado.
2. **Não percorre subpastas.** Apenas os arquivos no primeiro nível da origem são organizados; pastas e seu conteúdo ficam intactos.
3. **Ignora arquivos ocultos.** Nomes começando com `.` (como `.DS_Store`, `.gitignore`) permanecem na origem.
4. **Valida os caminhos antes de começar.** A execução é recusada se:
   - a origem não existe ou não é uma pasta;
   - origem e destino são a mesma pasta;
   - o destino fica **dentro** da origem;
   - o destino existe, mas é um arquivo.
5. **Falhas não interrompem o lote.** Se um arquivo não puder ser movido (por exemplo, por falta de permissão), o erro é registrado no log, contado no resumo, e os demais arquivos continuam sendo processados.
6. **Nunca perde dados em uma falha.** Se o arquivo não puder ser removido da origem (por exemplo, numa pasta só leitura), a cópia recém-criada no destino é apagada e ele continua só na origem, com a falha registrada. Só num caso extremo (essa cópia também não pode ser apagada, ou o processo é interrompido no meio da operação) ele pode ficar na origem *e* no destino — nunca em nenhum dos dois.
7. **Links simbólicos para arquivos são movidos como links**, sem copiar o conteúdo para onde apontam. Links quebrados e links para pastas ficam na origem e o log registra `Ignorado (link quebrado) <caminho>` ou `Ignorado (link para pasta) <caminho>` (também no `--dry-run`); eles não entram no total nem contam como falha. Links com nome oculto continuam ignorados em silêncio, como qualquer arquivo oculto.
8. **Não segue links simbólicos plantados no destino.** Se `sortsafe.log` for um link, a execução é recusada antes de mover qualquer arquivo; se uma subpasta de categoria (como `Documentos/`) for um link, os arquivos destinados a ela não são movidos e a falha é registrada. Assim, ninguém consegue desviar seus arquivos ou fazer o log escrever em outro arquivo.
9. **O log não pode ser forjado por nomes de arquivo.** Caracteres de controle em nomes (como quebras de linha) são escapados (`\n`) antes de irem para o log.
10. **Toda organização pode ser desfeita**, com as mesmas garantias: o desfazer nunca sobrescreve e não segue links simbólicos plantados no destino.
11. **O registro do desfazer não pode ser usado para mover arquivos para outros lugares.** A pasta `.sortsafe/` é criada só para o seu usuário (`0700`, arquivos `0600`), e o desfazer recusa registros que sejam links simbólicos, pertençam a outro usuário ou possam ser alterados por outros. Cada arquivo só pode voltar **diretamente** para a origem registrada, nunca com nome oculto (que a organização jamais move), e só pode sair de **dentro** do destino, nunca de uma pasta oculta dele (como a `.sortsafe/`); uma única linha fora dessas regras invalida o registro inteiro. Além disso, cada execução precisa constar num índice privado guardado na sua conta (fora do destino), então um registro forjado — por exemplo, num disco externo preparado em outro computador — é recusado.
12. **Regras personalizadas só escolhem subpastas do destino.** Uma `pasta` precisa ser relativa, sem `..` e sem partes começando com `.` (o que protege a `.sortsafe/`); o nome do arquivo nunca vem da regra, então colisões continuam ganhando sufixo. O `sortsafe.toml` do destino é lido sem seguir links simbólicos e com limite de 1 MiB.

<details>
<summary><strong>Como a movimentação atômica funciona</strong></summary>

<br>

Funções comuns como `shutil.move` e `os.rename` **substituem silenciosamente** um arquivo existente no macOS e no Linux. Por isso o SortSafe usa sua própria função, `move_without_overwrite`:

- **No mesmo disco:** cria um *hard link* no destino com `os.link` — operação que o sistema operacional recusa se o nome já existir — e só então remove o original.
- **Entre discos diferentes** ou em sistemas sem suporte a hard links (como pendrives em exFAT): copia o conteúdo para um arquivo aberto em modo exclusivo (`"xb"`), que também falha se o nome já existir, preserva as datas e permissões (aplicadas pelo descritor do arquivo aberto, e não pelo nome, para não atingir outro arquivo caso o nome seja trocado por um link), e só então remove o original. Se a cópia falhar no meio, o arquivo parcial é apagado.

Quando o nome está ocupado, o SortSafe tenta o próximo sufixo `(n)` até encontrar um livre.

</details>

## Log de execução

Toda execução — inclusive as simulações — acrescenta entradas em `sortsafe.log`, na raiz da pasta de destino:

```text
2026-10-17 20:53:49,246 INFO Início: origem=Downloads destino=Organizados modo=hibrido dry_run=True
2026-10-17 20:53:49,246 INFO SIMULAÇÃO Downloads/contrato.pdf -> Organizados/Documentos/2024/03/contrato.pdf
2026-10-17 20:53:49,246 INFO SIMULAÇÃO Downloads/ferias.jpg -> Organizados/Imagens/2024/03/ferias.jpg
2026-10-17 20:53:49,246 INFO Fim: total=7 movidos=0 simulados=7 falhas=0
2026-10-17 20:53:49,286 INFO Início: origem=Downloads destino=Organizados modo=hibrido dry_run=False
2026-10-17 20:53:49,287 INFO Movido Downloads/contrato.pdf -> Organizados/Documentos/2024/03/contrato.pdf
2026-10-17 20:53:49,287 INFO Movido Downloads/ferias.jpg -> Organizados/Imagens/2024/03/ferias.jpg
2026-10-17 20:53:49,288 INFO Fim: total=7 movidos=7 simulados=0 falhas=0
```

*(caminhos encurtados para leitura; no log real eles são absolutos)*

O log é útil para conferir uma simulação, auditar o que foi movido e encontrar o novo local de um arquivo. Falhas aparecem como `ERROR Falha ao processar ...`, com o detalhe do erro.

Links simbólicos quebrados e links para pastas na origem não são movidos: o log registra `INFO Ignorado (link quebrado) ...` ou `INFO Ignorado (link para pasta) ...`, e eles não entram no `total`.

Se a origem fica dentro do destino (por exemplo, `--destino ~ --origem ~/Downloads`), um arquivo cujo alvo é o próprio lugar onde ele já está não é movido nem renomeado: o log mostra `INFO Já organizado ...`, a linha `Fim:` ganha `ja_organizados=N` e o resumo da CLI mostra `N já organizados`. Isso vale também no `--dry-run` e em discos que não diferenciam maiúsculas (padrão do macOS): uma pasta `imagens` já existente conta como o lugar de `Imagens`.

> **Nota:** mesmo no `--dry-run`, a pasta de destino é criada (vazia, exceto pelo log), para que a simulação possa ser registrada.

## Códigos de saída

Úteis para usar o SortSafe em scripts e automações:

| Código | Significado |
|---|---|
| `0` | Sucesso: todos os arquivos foram movidos (ou simulados) |
| `1` | Concluído, mas pelo menos um arquivo falhou — veja o log |
| `2` | Erro de validação: caminho inválido, inexistente ou não informado, arquivo de regras ausente ou inválido, ou o histórico do desfazer não pôde ser gravado (nada é movido) |
| `130` | Cancelado pelo usuário (`Ctrl+C` / `Ctrl+D`) |

No `sortsafe desfazer`, o código `1` também indica arquivos não encontrados (ou que a execução não pôde ser marcada como desfeita — rodar de novo conclui a marcação), e o `2` também indica que não há nada para desfazer ou que o registro é inválido.

Mensagens de erro são escritas em `stderr`, e a barra de progresso só aparece quando a saída é um terminal — então redirecionar a saída para um arquivo produz apenas o resumo.

## Como funciona

O código é dividido em camadas, e cada uma só enxerga as de dentro:

- **`domain/`** é o núcleo puro (categorias, regras, planejamento do alvo, formato e validação dos registros), sem acesso a disco nem log.
- **`fs.py`, `log.py`, `history.py` e `rules_file.py`** são a casca de E/S: operações de disco protegidas, log, registro das execuções e leitura do arquivo de regras.
- **`organize.py` e `undo.py`** são os casos de uso, que juntam o núcleo e a casca sem depender da CLI — o que permite testá-los diretamente.
- **`cli.py`** cuida apenas da interface: argumentos, perguntas, mensagens e código de saída.

Essas dependências são verificadas por `tests/test_architecture.py`, que também limita cada função a 40 linhas.

```mermaid
flowchart TD
    A([sortsafe]) --> B[cli.py<br/>lê argumentos ou pergunta caminhos]
    B --> C[organize.py<br/>organize]
    C --> D{validate_paths}
    D -- inválido --> E([erro · código 2])
    D -- ok --> R[rules_file.find_rules<br/>valida regras com domain.rules<br/>antes de criar qualquer coisa]
    R -- inválidas --> E
    R -- ok --> F[cria destino e abre o log<br/>log.py]
    F --> G[fs.list_source_files<br/>1º nível, sem ocultos nem subpastas]
    G --> H[para cada arquivo:<br/>domain.planning calcula o alvo<br/>pelo modo, categorias e regras]
    H --> I{--dry-run?}
    I -- sim --> J[fs.collision_safe_path<br/>prevê nome livre e registra SIMULAÇÃO]
    I -- não --> K[history.RunRecorder abre o registro<br/>fs.make_real_dirs e fs.move_to_free_path<br/>com sufixo n se ocupado]
    K -- falha --> L[registra erro e conta falha]
    J --> M[RunSummary]
    K --> M
    L --> M
    M --> N([resumo · código 0 ou 1])
```

| Peça | Responsabilidade |
|---|---|
| `organize(options, *, on_progress)` | Ponto de entrada da lógica; devolve um `RunSummary` com `total`, `moved`, `skipped` (simulados), `failed` e `already_in_place` (arquivos que já estavam no lugar) |
| `validate_paths` | Normaliza os caminhos e rejeita combinações perigosas |
| `_target_for` | Calcula o caminho de destino conforme o modo e a data de modificação |
| `move_without_overwrite` | Move de forma atômica, recusando substituir arquivos |
| `collision_safe_path` | No dry-run, prevê o nome livre — considerando também os arquivos já simulados no mesmo lote |
| `history.RunRecorder` / `load_pending_run` | Grava o registro JSON Lines de cada execução e o lê e valida no desfazer |
| `undo(destination, *, dry_run, on_progress)` | Ponto de entrada do desfazer; devolve um `UndoSummary` |
| `domain/` | Núcleo puro, sem disco nem log: categorias (`EXTENSION_TYPES`), regras, planejamento do alvo e formato dos registros |
| `rules_file.find_rules` / `Rules.folder_for` | Lê e valida o `sortsafe.toml` e escolhe a pasta de cada arquivo |

## Estrutura do projeto

```text
SortSafe/
├── src/sortsafe/
│   ├── __init__.py      # versão do pacote
│   ├── cli.py           # interface de linha de comando
│   ├── organize.py      # caso de uso de organização (independente da CLI)
│   ├── undo.py          # caso de uso do desfazer
│   ├── fs.py            # operações de disco protegidas
│   ├── log.py           # log persistente
│   ├── history.py       # registro estruturado de cada execução
│   ├── rules_file.py    # leitura do arquivo de regras
│   └── domain/          # núcleo puro, sem E/S
│       ├── __init__.py
│       ├── errors.py        # OrganizerError e NothingToUndoError
│       ├── categories.py    # Mode, EXTENSION_TYPES e category_for
│       ├── rules.py         # Rules e parse_rules
│       ├── planning.py      # alvo de cada arquivo e nomes candidatos
│       └── records.py       # formato e validação dos registros
├── .github/
│   ├── workflows/
│   │   └── ci.yml       # integração contínua (Linux e macOS)
│   └── dependabot.yml   # atualização mensal das actions e do uv.lock
├── tests/
│   ├── domain/              # testes do núcleo puro
│   ├── test_architecture.py # camadas e tamanho das funções
│   ├── test_cli.py          # códigos de saída, mensagens, prompts
│   ├── test_organize.py     # modos, colisões, segurança, validações
│   ├── test_history.py      # gravação e validação do registro
│   ├── test_rules.py        # validação e leitura das regras
│   └── test_undo.py         # desfazer
├── docs/exemplos/       # regras prontas: PARA e Johnny.Decimal
├── scripts/
│   └── benchmark.py     # medição de desempenho (fora do pacote e do CI)
├── pyproject.toml       # metadados, dependências e configuração das ferramentas
├── uv.lock              # versões travadas das dependências de desenvolvimento
├── CHANGELOG.md         # mudanças de cada versão
├── CLAUDE.md            # guia de arquitetura e regras para o Claude Code
├── LICENSE
└── README.md
```

## Desenvolvimento

O projeto usa [uv](https://docs.astral.sh/uv/) para ambiente e dependências, [Ruff](https://docs.astral.sh/ruff/) para lint e formatação (linhas de até 100 caracteres), [Pyright](https://microsoft.github.io/pyright/) em **modo estrito** para tipagem (código e testes) e [pytest](https://docs.pytest.org/) para testes.

```bash
uv sync --all-groups     # instala as ferramentas de desenvolvimento

uv run pytest            # roda os testes e mede a cobertura
uv run ruff check .      # lint
uv run ruff format .     # formatação
uv run pyright           # checagem de tipos
```

O `uv run pytest` mede a cobertura de linhas e ramos de `src/sortsafe` (com `pytest-cov`, configurado no `pyproject.toml`), mostra as linhas que faltam e falha se ela ficar abaixo de 95%, igual no seu computador e no CI.

O mesmo conjunto (lint, formatação, tipos e testes) roda automaticamente no [GitHub Actions](.github/workflows/ci.yml) a cada push na `main` e em pull requests, no Linux (Python 3.14 e 3.15) e no macOS (Python 3.14). As actions do CI são fixadas pelo SHA completo do commit (com a versão em comentário), e o [Dependabot](.github/dependabot.yml) abre, uma vez por mês, PRs para atualizá-las e para as dependências de desenvolvimento do `uv.lock`.

Para rodar um teste específico (com `--no-cov`, já que um subconjunto dos testes não alcança a cobertura mínima):

```bash
uv run pytest --no-cov tests/test_organize.py::test_collision_gets_safe_suffix
uv run pytest --no-cov -k dry_run
```

### Convenções

- **Idioma:** textos para o usuário, mensagens de log, opções da CLI e docstrings em português; identificadores no código em inglês.
- **Testes:** todo comportamento novo vem acompanhado de testes em `tests/`. Os testes chamam `organize(...)` diretamente e usam pastas temporárias do pytest (`tmp_path`) — nenhum arquivo real é tocado.
- **Antes de cada commit:** `pytest`, `ruff check`, `ruff format` e `pyright` devem passar sem erros.
- **Segurança em primeiro lugar:** mudanças não podem enfraquecer as [garantias de segurança](#garantias-de-segurança). Em particular, não substitua `move_without_overwrite` por `shutil.move` ou `os.rename`.

## Limitações conhecidas

- **A data vem da última modificação**, não da data de criação nem de metadados internos (como EXIF de fotos). Arquivos copiados de outro lugar podem ter a data da cópia.
- **Regras só olham nome e extensão**, não data, tamanho nem conteúdo.
- **Arquivos ocultos sempre são ignorados**; não há opção para incluí-los.
- **Links quebrados e links para pastas não são organizados**: ficam na origem, com uma linha `Ignorado` no log. O conteúdo de uma pasta apontada por link nunca é percorrido.
- **Testado em macOS e Linux** (pelo CI). **Windows ainda não é suportado:** a movimentação atômica depende de `os.link` sem seguir links simbólicos, recurso que o Python não oferece no Windows.

## Licença

Distribuído sob a licença MIT — veja [LICENSE](LICENSE) para o texto completo.

Copyright © 2026 Jhonatta Wesley.

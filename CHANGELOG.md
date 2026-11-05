# Changelog

Todas as mudanças relevantes do SortSafe. O formato segue o [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/) e o projeto usa [versionamento semântico](https://semver.org/lang/pt-BR/).

## [Não lançado]

## [0.3.0] - 2026-11-05

### Adicionado

- Medição de cobertura dos testes (`pytest-cov`, linhas e ramos) em todo `uv run pytest`, com mínimo de 95%, e badge de cobertura no README.
- Metadados do pacote no `pyproject.toml`: autor, palavras-chave, classificadores (Python 3.14 e 3.15, MIT, POSIX, macOS, Linux, console, utilitários, sistemas de arquivos) e links para o repositório, o changelog e as issues.
- O README mostra como instalar sem clonar o repositório (`uv tool install git+https://github.com/jhonWesleyy/SortSafe`), inclusive numa versão fixa (`@v0.3.0`).
- Dependabot (`.github/dependabot.yml`) para as actions do CI e o `uv.lock`, com atualização mensal.

### Corrigido

- Quando o arquivo não pode ser removido da origem (ex.: pasta só leitura), a cópia criada no destino é apagada: antes ele ficava nos dois lugares, sem entrar no histórico do desfazer, e a execução seguinte criava `arquivo (1).ext`.
- Com a origem dentro do destino (ex.: `--origem D/Imagens --destino D --modo tipo`), um arquivo que já está no lugar certo não é mais renomeado para `foto (1).jpg` nem contado como movido; o log registra `Já organizado`. O `--dry-run` se comporta igual. Em discos que não diferenciam maiúsculas (padrão do macOS), uma pasta `imagens` também conta como o lugar de `Imagens`.
- O log é fechado mesmo quando a listagem da pasta de origem falha (ex.: sem permissão de leitura).
- A linha `Início:` do log e o aviso de regras ignoradas no modo data escapam caracteres de controle nos caminhos da origem, do destino e das regras, como as demais linhas.

### Alterado

- Links simbólicos quebrados e links para pastas na origem continuam fora da organização, mas agora o log registra `Ignorado (link quebrado) <caminho>` ou `Ignorado (link para pasta) <caminho>` (também no `--dry-run`); antes eram ignorados sem aviso. Eles não entram no total nem contam como falha.
- Novas extensões reconhecidas: `.heic` `.heif` `.tif` `.tiff` (Imagens), `.md` `.epub` `.pages` (Documentos), `.numbers` (Planilhas), `.key` (Apresentacoes), `.webm` `.m4v` (Videos), `.aac` `.ogg` `.opus` (Audio) e `.gz` `.bz2` `.xz` `.tgz` `.tar.gz` `.tar.bz2` `.tar.xz` (Compactados), além da nova categoria **Instaladores** (`.dmg` `.pkg` `.exe` `.msi` `.deb` `.rpm` `.appimage`), que também pode ser renomeada em `[pastas]`. Arquivos dessas extensões, que antes iam para `Outros`, agora vão para essas pastas.
- Extensões compostas (`.tar.gz`, `.tar.bz2`, `.tar.xz`) são reconhecidas pelo fim do nome, sem diferenciar maiúsculas, antes do último sufixo. Regras personalizadas continuam tendo prioridade sobre as categorias embutidas.
- `RunSummary` ganhou o campo `already_in_place`, e o resumo da CLI mostra `N já organizados` quando há algum.
- `sortsafe.cli.main` aceita `argv` (padrão: `sys.argv[1:]`), o que facilita chamá-la de outro código e dos testes.

### Segurança

- As actions do CI são fixadas pelo SHA completo do commit, em vez de tags que podem ser movidas.

## [0.2.0] - 2026-10-20

### Adicionado

- **`sortsafe desfazer`**: devolve à origem os arquivos da organização mais recente ainda não desfeita naquele destino. Funciona como pilha e tem `--dry-run`. Nunca sobrescreve: se o nome original estiver ocupado, o arquivo volta com sufixo `(n)`. Arquivos que sumiram do destino são pulados, e só são removidas as pastas que a própria organização criou.
- **Registro de cada execução** em `<destino>/.sortsafe/execucoes/`, conferido num índice privado da sua conta (`~/.local/state/sortsafe/`). Por isso só é possível desfazer organizações feitas por você, neste computador.
- **Regras personalizadas** (`sortsafe.toml`, ou `--regras ARQUIVO`): escolhem a pasta de cada arquivo por padrão de nome e/ou extensão, renomeiam as categorias embutidas e definem o modo padrão (`tipo` ou `hibrido`). Há exemplos prontos de PARA e Johnny.Decimal em `docs/exemplos/`.
- Script de medição de desempenho (`scripts/benchmark.py`), fora do pacote.

### Corrigido

- Erros ao ler o arquivo de regras (permissão, falha de leitura, ciclo de links) dizem qual arquivo e o motivo, em vez de uma mensagem crua do sistema.

### Alterado

- **Python 3.14 ou mais novo** é o mínimo. O CI testa o 3.14 (Linux e macOS) e o 3.15 (Linux).
- O código foi separado em camadas: um núcleo puro (`sortsafe.domain`), módulos que acessam o disco (`fs`, `log`, `history`, `rules_file`), os casos de uso (`organize`, `undo`) e a CLI. Um teste de arquitetura garante essa separação. A saída, os códigos de saída e os formatos de arquivo continuam os mesmos.

### Segurança

- O desfazer só aceita registros válidos e privados. Ele recusa registros que sejam links simbólicos, que pertençam a outro usuário ou possam ser alterados por outros, ou que não constem no índice local. Também recusa linhas que levem arquivos para fora da origem, que tirem arquivos de fora do destino ou que envolvam nomes ocultos.
- As regras só escolhem subpastas do destino: pastas absolutas, com `..` ou com partes ocultas são recusadas, e o `sortsafe.toml` do destino é lido sem seguir links simbólicos.

## 0.1.0 - 2026-10-18

### Adicionado

- Organização dos arquivos do primeiro nível de uma pasta por tipo, data (ano/mês) ou ambos (`--modo tipo|data|hibrido`), com `--dry-run`, barra de progresso e log em `<destino>/sortsafe.log`.
- Movimentação atômica que nunca sobrescreve: colisões ganham sufixo `(n)`, inclusive quando outro programa cria o arquivo no meio da execução.
- Arquivos ocultos e subpastas da origem são ignorados; o destino não pode ficar dentro da origem; o log não segue links simbólicos e escapa caracteres de controle dos nomes.
- Subpastas de categoria que sejam links simbólicos são recusadas, para um link plantado no destino não desviar arquivos.
- A ajuda do `--modo` descreve a estrutura que cada modo cria.
- CI no GitHub Actions (Ruff, Pyright estrito e pytest).

[Não lançado]: https://github.com/jhonWesleyy/SortSafe/compare/v0.3.0...HEAD
[0.3.0]: https://github.com/jhonWesleyy/SortSafe/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/jhonWesleyy/SortSafe/releases/tag/v0.2.0

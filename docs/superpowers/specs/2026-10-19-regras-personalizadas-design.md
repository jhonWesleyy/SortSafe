# Design: regras personalizadas (`sortsafe.toml`)

Data: 2026-10-19 · Status: aprovado em 2026-10-19

## Intenção

Hoje o SortSafe só conhece as categorias fixas de `EXTENSION_TYPES` (Imagens, Documentos, ...) e manda o resto para `Outros`. Cada pessoa organiza seus arquivos de um jeito: faturas numa pasta própria, livros `.epub` separados de documentos, ou um método inteiro como PARA ou Johnny.Decimal. As regras personalizadas deixam o usuário dizer, num arquivo de texto, **para qual pasta do destino** vai cada arquivo, por nome ou extensão, sem mudar nenhuma garantia de segurança.

## Objetivos

- Permitir regras próprias, avaliadas em ordem, que levam arquivos para uma pasta escolhida dentro do destino, por **padrão de nome** e/ou **extensão**.
- Permitir **renomear as categorias embutidas** (inclusive `Outros`), para encaixá-las numa estrutura como PARA ou Johnny.Decimal sem reescrever todas as extensões.
- Permitir que o arquivo defina o **modo padrão** daquele destino.
- Oferecer **exemplos prontos** de PARA e Johnny.Decimal, para copiar e adaptar.
- Recusar arquivo de regras inválido **antes** de mover qualquer coisa, com mensagem clara (inclusive no `--dry-run`, que passa a servir para testar as regras).

## Não objetivos

- Regras por data, tamanho, conteúdo ou metadados (EXIF etc.).
- Expressões regulares (só padrões de nome do tipo `*fatura*`).
- Renomear arquivos; as regras só escolhem a pasta.
- Configuração global do usuário (`~/.config/sortsafe/...`); por ora as regras pertencem a um destino ou são passadas explicitamente.
- Um subcomando para criar/validar regras; o `--dry-run` cumpre esse papel.
- Windows (continua fora de escopo).

## Antiobjetivos (seria um fracasso mesmo que "funcionasse")

- Uma regra conseguir levar um arquivo para **fora do destino**, para uma pasta oculta (como `.sortsafe/`) ou passando por link simbólico.
- Um arquivo de regras plantado no destino (ex.: disco externo) conseguir qualquer coisa além de escolher subpastas do próprio destino.
- Mudar o comportamento de quem não usa regras: sem arquivo de regras, tudo continua exatamente igual.
- Quebrar o desfazer: execuções com regras precisam ser desfeitas como qualquer outra.

## Comportamento

### Onde o arquivo é procurado

1. `--regras ARQUIVO` na linha de comando, se informado. Se não existir ou for inválido: erro (código `2`).
2. Senão, `<destino>/sortsafe.toml`, se existir. Assim as regras "moram" com a pasta organizada e valem toda vez que ela for usada como destino.
3. Senão, sem regras (comportamento atual).

`<destino>/sortsafe.toml` é aberto sem seguir link simbólico (`O_NOFOLLOW`), precisa ser arquivo regular e ter no máximo 1 MiB; caso contrário, erro. Não há checagem de dono: o pior que um arquivo plantado consegue é escolher subpastas válidas do destino (ver Segurança), o mesmo que o usuário já aceita ao usar aquele destino.

### Formato

TOML lido com `tomllib` (biblioteca padrão, sem dependência nova). Chaves desconhecidas são erro, para pegar erros de digitação.

```toml
versao = 1               # obrigatória; só 1 é aceita
modo = "tipo"            # opcional: tipo | data | hibrido

# Renomeia categorias embutidas (opcional). Chave = nome da categoria embutida.
[pastas]
Imagens = "20-29 Mídia/21 Imagens"
Outros = "90-99 Diversos/91 Outros"

# Regras em ordem; a primeira que casar vence (opcional).
[[regras]]
pasta = "10-19 Finanças/11 Faturas"
nome = ["*fatura*", "*boleto*"]    # texto ou lista; padrões do tipo glob
extensoes = [".pdf"]               # texto ou lista

[[regras]]
pasta = "Livros"
extensoes = [".epub", ".mobi"]
```

- `[[regras]]`: cada regra tem `pasta` (obrigatória) e pelo menos um entre `nome` e `extensoes`. Com os dois, o arquivo precisa casar **ambos**; dentro de cada lista, basta casar **um** item.
- `nome`: padrão glob (`*`, `?`, `[...]`) comparado ao nome completo do arquivo, sem diferenciar maiúsculas de minúsculas (`casefold` dos dois lados, `fnmatchcase`).
- `extensoes`: cada item começa com `.`; casa se o nome (em `casefold`) termina com ela e é mais longo que ela. Isso permite extensões compostas como `.tar.gz`.
- `[pastas]`: as chaves precisam ser categorias embutidas (`Imagens`, `Documentos`, `Planilhas`, `Apresentacoes`, `Videos`, `Audio`, `Compactados`, `Outros`); valores são pastas.
- `modo`: usado quando `--modo` não é informado. Precedência: `--modo` > `modo` do arquivo > `hibrido`.

### Como a pasta de cada arquivo é escolhida

A "categoria" de um arquivo passa a ser uma pasta (possivelmente com vários níveis):

1. a `pasta` da primeira regra que casar;
2. senão, a categoria embutida pela extensão, trocada pelo valor de `[pastas]` se houver;
3. senão, `Outros` (ou o valor de `[pastas].Outros`).

Essa pasta ocupa o lugar da categoria nos modos existentes: `tipo` → `<destino>/<pasta>/arquivo`; `hibrido` → `<destino>/<pasta>/AAAA/MM/arquivo`. No modo `data` não há categoria, então as regras não se aplicam: se `--regras` for passado junto com modo `data` (vindo da CLI ou do arquivo), é erro; um `<destino>/sortsafe.toml` encontrado automaticamente com modo `data` vindo da CLI é ignorado, com uma linha no log dizendo isso.

### Validação das pastas

Cada `pasta` (em regras e em `[pastas]`) deve:

- ser texto não vazio, com `/` como separador;
- ser relativa (não começar com `/`) e não ter componentes vazios (`a//b`, `/` no fim), `.` ou `..`;
- não ter componente começando com `.` (protege `.sortsafe/` e evita pastas ocultas que a própria organização ignoraria);
- não conter NUL nem caracteres de controle.

Um único erro invalida o arquivo inteiro. A mensagem diz o arquivo, a regra (por número, a partir de 1) ou a chave, e o motivo, por exemplo: `Regras inválidas em /x/sortsafe.toml: regra 2: "pasta" não pode conter "..".`

### Saída, log e desfazer

- O log `Início:` ganha `regras=<caminho ou nenhuma>`; o modo registrado é o efetivo.
- O resumo da CLI ganha a linha `Regras: <caminho>` quando um arquivo foi usado.
- As pastas criadas continuam passando por `make_real_dirs` (recusa links) e sendo registradas no histórico; o desfazer não muda.
- Códigos de saída inalterados: arquivo de regras ausente/inválido é `2`.

### Exemplos prontos

`docs/exemplos/para.toml` e `docs/exemplos/johnny-decimal.toml`, comentados, citados no README. Copiar um deles para `<destino>/sortsafe.toml` e rodar com `--dry-run` é o caminho sugerido.

## Segurança

- Todo destino calculado continua dentro do destino: as pastas são validadas como relativas, sem `..`, sem componentes ocultos, e criadas por `make_real_dirs`, que já recusa links simbólicos no caminho.
- O nome do arquivo nunca vem da regra, então colisões continuam tratadas por `move_to_free_path` (nunca sobrescreve).
- A leitura de `<destino>/sortsafe.toml` não segue links e tem limite de tamanho; o arquivo nunca é escrito pelo SortSafe.
- O arquivo de regras fica no destino, que nunca é origem, então ele não é movido pela organização.

## Restrições

- Python 3.11+, sem dependências novas, Pyright estrito, Ruff.
- `core.py` continua independente da CLI. A leitura e validação das regras ficam num módulo novo (`rules.py`), com uma função de entrada que devolve um objeto imutável; `OrganizerOptions` ganha um campo opcional de regras (padrão: nenhuma), e `organize` usa esse objeto para escolher a pasta.
- `--modo` na CLI deixa de ter padrão fixo no `argparse`, para a precedência funcionar; a ajuda passa a dizer "padrão: o do arquivo de regras ou hibrido".
- Testes em `tests/` para cada regra de validação, para a ordem de avaliação, para a precedência de modo, para o arquivo automático no destino (incluindo link simbólico recusado) e para um desfazer de execução com regras.
- Atualizar README (seção "Regras personalizadas", exemplos, uso de `--regras`) e CLAUDE.md (arquitetura).

## Deixado para quem implementar

- Nomes internos de tipos e funções, e como `organize` recebe as regras (objeto pronto em `OrganizerOptions`, carregado pela CLI ou por `organize` a partir de um caminho).
- Texto exato das mensagens de erro, desde que digam arquivo, local e motivo.
- O conteúdo dos exemplos de PARA e Johnny.Decimal.

## Decisões tomadas por mim (Claude), para revisão

- Arquivo procurado em `--regras` e depois em `<destino>/sortsafe.toml`; sem configuração global.
- Primeira regra que casa vence; `nome` e `extensoes` combinados com "e", itens de cada lista com "ou".
- Glob em vez de expressão regular; comparação sem diferenciar maiúsculas.
- Renomear categorias embutidas via `[pastas]`, inclusive `Outros`.
- `modo` opcional no arquivo, com a CLI tendo precedência.
- Regras não se aplicam ao modo `data`.
- PARA e Johnny.Decimal como arquivos de exemplo, não como modos embutidos.
- `versao` obrigatória e chaves desconhecidas recusadas.

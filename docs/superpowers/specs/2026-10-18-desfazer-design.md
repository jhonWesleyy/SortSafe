# Design: desfazer execução (`sortsafe desfazer`)

Data: 2026-10-18 · Status: aprovado em 2026-10-18

## Intenção

O SortSafe promete nunca perder nem sobrescrever arquivos. O desfazer completa essa promessa: se o resultado de uma organização não agradou (modo errado, destino errado, arquivos que não deviam ter saído da origem), o usuário consegue devolver tudo para onde estava com um comando, sem procurar arquivo por arquivo no log.

## Objetivos

- Devolver para a origem os arquivos movidos por uma execução, a partir de um registro estruturado gravado durante essa execução.
- Funcionar como pilha: cada `sortsafe desfazer` reverte a execução mais recente ainda não desfeita; repetir o comando volta mais um passo.
- Manter todas as garantias atuais: nunca sobrescrever, nunca seguir links simbólicos plantados, nunca interromper o lote por falha de um arquivo.
- Oferecer `--dry-run` também no desfazer.

## Não objetivos

- Desfazer execuções feitas antes desta funcionalidade (não têm registro estruturado; reconstruir a partir do `sortsafe.log` de texto não é confiável, pois nomes são escapados).
- Escolher uma execução específica numa lista, ou "refazer" depois de desfazer.
- Execuções simultâneas no mesmo destino.
- Suporte a Windows (continua fora de escopo do projeto).

## Antiobjetivos (seria um fracasso mesmo que "funcionasse")

- Qualquer arquivo sobrescrito ou apagado pelo desfazer.
- Um registro adulterado conseguir levar arquivos para fora da origem registrada, ou criar arquivos em lugares arbitrários da conta do usuário.
- Mudar o uso atual: `sortsafe --origem ... --destino ... [--modo] [--dry-run]` continua funcionando exatamente igual.

## Decisões do usuário

1. **Pilha**: desfaz a execução mais recente ainda não desfeita; repetir volta mais um passo.
2. **Subcomando**: `sortsafe desfazer --destino PASTA [--dry-run]`.
3. **Registro estruturado** numa pasta oculta `.sortsafe/` dentro do destino, um arquivo por execução.
4. **Lugar original ocupado**: devolver com sufixo (`contrato (1).pdf`), como já acontece nas colisões da organização.
5. **Arquivo apagado, movido ou renomeado no destino**: pular e listar no resumo, sem interromper. **Arquivo editado** depois de organizado (mesmo caminho, conteúdo diferente): devolver normalmente.
6. **Pastas vazias**: remover apenas as que ficarem vazias **e** tiverem sido criadas por aquela execução.
7. **`--dry-run`** disponível no desfazer.
8. **Sem suporte** a execuções anteriores à funcionalidade.

## Comportamento

### Organização (mudança no fluxo atual)

- Execuções reais (não dry-run) passam a gravar um registro em `<destino>/.sortsafe/execucoes/<id>.jsonl`.
- O `<id>` é ordenável pelo tempo: `AAAAMMDD-HHMMSS-<6 hex aleatórios>` (ex.: `20261018-143005-a1b2c3`).
- Formato JSON Lines, gravado **incrementalmente** (uma linha por evento, com `flush` a cada linha), para que uma execução interrompida no meio (Ctrl+C, queda de energia) ainda possa ser desfeita no que chegou a mover:
  - 1ª linha, cabeçalho: `{"tipo": "execucao", "versao": 1, "id": ..., "inicio": <ISO 8601>, "origem": <caminho absoluto resolvido>, "destino": <idem>, "modo": ...}`
  - uma linha por pasta criada pela execução: `{"tipo": "pasta", "caminho": ...}` (somente quando `_make_real_dirs` de fato criou a pasta, não quando ela já existia)
  - uma linha por arquivo movido com sucesso: `{"tipo": "movido", "de": <caminho original>, "para": <caminho final no destino>}`
- O registro é criado **somente quando o primeiro arquivo vai ser movido**: execuções sem nenhum arquivo movido (origem vazia, tudo falhou, dry-run) não deixam registro, para não "gastar" um passo da pilha com uma execução vazia.
- Caminhos são gravados como texto JSON (que preserva qualquer caractere do nome, inclusive quebras de linha, sem ambiguidade). Nomes que não forem UTF-8 válido usam `os.fsencode`/`os.fsdecode` com `surrogateescape` para não falhar.
- `.sortsafe/` e `execucoes/` são criadas sem seguir links simbólicos (mesma regra de `_make_real_dirs`) e com modo `0o700`; o arquivo de registro é aberto com `O_NOFOLLOW | O_EXCL` e modo `0o600`. Os modos explícitos garantem que a checagem de permissões do desfazer (ver Segurança) aceite os próprios registros mesmo com `umask` permissivo (ex.: `002`).
- A pasta `.sortsafe/` nunca é tocada pela organização em si: ela fica no destino, e o destino nunca é lido como origem (e, mesmo que fosse, ocultos são ignorados).

### Desfazer

`sortsafe desfazer --destino PASTA [--dry-run]` (se `--destino` for omitido, é perguntado como na organização).

1. Localiza em `<destino>/.sortsafe/execucoes/` o registro mais recente (ordem do `<id>`) que **não** está marcado como desfeito.
2. Valida o registro (ver Segurança). Se inválido, recusa com erro de validação.
3. Para cada linha `movido`, na ordem inversa da gravação:
   - se `para` não existe mais (apagado, movido ou renomeado): pula e registra como "não encontrado". A checagem usa `os.path.lexists`, para que um link simbólico organizado cujo alvo sumiu ainda seja devolvido como link;
   - senão, devolve para `de`, recriando a pasta de origem se ela não existir mais, com `move_without_overwrite` e sufixo `(n)` se `de` estiver ocupado (reaproveitar `_move_to_free_path`);
   - falhas de `OSError` são registradas e contadas sem interromper.
4. Remove, da mais profunda para a mais rasa, as pastas listadas nas linhas `pasta` que estiverem vazias, usando `os.rmdir` (que falha sozinho se a pasta não estiver vazia; essa falha é silenciosa e não conta como erro).
5. Marca o registro como desfeito (ver Formato da marcação), mesmo que alguns arquivos tenham sido pulados ou falhado: o próximo `desfazer` vai para a execução anterior. Os pulados/falhos ficam listados no resumo e no `sortsafe.log`.
6. Escreve no `sortsafe.log` de texto o mesmo tipo de linha que a organização (`Devolvido A -> B`, `Não encontrado ...`, `Falha ao devolver ...`), passando nomes por `_printable`.

Com `--dry-run`: mostra e registra no log o que seria devolvido (já com os sufixos previstos, reaproveitando a lógica de `_collision_safe_path` com o conjunto de reservados), sem mover, sem remover pastas e sem marcar o registro como desfeito.

### Formato da marcação de desfeito

Ao final do desfazer, acrescentar uma última linha ao próprio registro: `{"tipo": "desfeita", "em": <ISO 8601>, "devolvidos": n, "nao_encontrados": n, "falhas": n}`. Um registro está desfeito se contém essa linha. *(Decisão de design: manter tudo num arquivo só evita estados inconsistentes entre dois arquivos.)*

### Saída e códigos de saída

- Resumo: `Desfeito: N arquivos devolvidos, M não encontrados, F falhas.` seguido, se houver, da lista dos não encontrados e falhos (nomes escapados), e da linha `Log: ...`.
- Em dry-run: `Simulação: N arquivos seriam devolvidos, M não encontrados.`
- Códigos: `0` tudo devolvido; `1` se houve não encontrados ou falhas; `2` se não há execução para desfazer, destino inválido ou registro inválido; `130` se o prompt for cancelado. Mensagem para "nada a desfazer": `Nada para desfazer em <destino>.`

## Segurança

O registro fica no destino, e o modelo de ameaça já adotado considera que alguém com escrita no destino pode plantar links simbólicos. Um registro adulterado não pode virar um jeito de mover arquivos para lugares arbitrários. Por isso, antes de desfazer:

- `.sortsafe/`, `execucoes/` e o arquivo de registro não podem ser links simbólicos (abrir com `O_NOFOLLOW`) e devem pertencer ao usuário atual (`st_uid == os.getuid()`) e não ser graváveis por grupo/outros. Se falhar: recusa com erro de validação explicando o motivo.
- O cabeçalho deve ter `versao` conhecida e `destino` igual ao destino resolvido passado na linha de comando.
- Nenhum caminho do registro pode conter componentes `..`; a comparação "dentro de" é feita sobre caminhos absolutos normalizados, sem `resolve()` (que seguiria links).
- Toda linha `movido` deve ter `para` **dentro do destino** e `de` **diretamente dentro da `origem` do cabeçalho** (`Path(de).parent == origem` e `Path(de).name` sem `/`). Toda linha `pasta` deve estar dentro do destino. Uma única linha inválida invalida o registro inteiro (não desfaz nada).
- No momento de devolver cada arquivo, toda pasta entre o destino e a pasta de `para` precisa ser pasta real, não link simbólico (mesma checagem de `_make_real_dirs`, mas sem criar nada). Caso contrário, aquele arquivo conta como falha. Isso impede que um registro adulterado combinado com uma pasta-link plantada no destino (ex.: `Documentos -> ~/.ssh`) faça o desfazer "devolver" à origem um arquivo que nunca foi organizado.
- **Índice local (decisão do usuário em 2026-10-18, após a revisão de segurança):** num disco externo que ignora donos, um registro forjado em outro computador passaria nas checagens de dono e permissão e poderia escolher uma `origem` sensível (ex.: `~/.ssh`). Por isso, cada execução também grava, **antes** do registro, `$XDG_STATE_HOME/sortsafe/execucoes/<id>.json` (padrão `~/.local/state/...`; pastas `0o700`, arquivo `0o600`, `O_EXCL | O_NOFOLLOW`) com `id`, `origem` e `destino`. O desfazer só aceita o registro pendente se essa entrada existir, for privada e conferir com o cabeçalho; o `id` precisa ter o formato esperado e ser igual ao nome do arquivo. Consequência aceita: organizações feitas em outra máquina ou outra conta não podem ser desfeitas.
- O `sortsafe.log` do desfazer é aberto com a mesma proteção da organização (`_NoFollowFileHandler`).
- A `origem` do cabeçalho é mostrada no resumo, para o usuário ver para onde os arquivos voltaram.
- Ao devolver, a origem é recriada com `mkdir(parents=True)` só se não existir; se existir mas for link simbólico, o comportamento é o mesmo da organização atual com a origem (a origem é escolha do usuário, então é aceita).

## Restrições

- Python 3.11+, sem dependências novas (JSON da biblioteca padrão), Pyright estrito, Ruff.
- `core.py` continua independente da CLI: a lógica do desfazer vive em `core.py` (ou num módulo novo `undo.py`/`history.py` dentro do pacote, à escolha de quem implementa) com uma função de entrada no estilo de `organize`, por exemplo `undo(destination: Path, *, dry_run: bool = False) -> UndoSummary`.
- A CLI precisa aceitar `sortsafe desfazer ...` **sem quebrar** `sortsafe --origem ...` (ver Deixado para quem implementar).
- Testes em `tests/` para cada comportamento acima, incluindo os cenários de segurança (registro com `de` fora da origem, registro com `para` fora do destino, registro de outro dono não testável sem root: testar ao menos o caso gravável por outros via `chmod`, registro como link simbólico).
- Atualizar README (nova seção "Desfazer", códigos de saída, garantias) e CLAUDE.md (arquitetura).

## Limitações conhecidas (aceitas)

- O desfazer identifica arquivos pelo caminho no destino. Se o usuário apagou um arquivo organizado e outro arquivo com o mesmo nome apareceu ali depois, esse outro arquivo será devolvido à origem (nada é perdido nem sobrescrito, mas ele muda de lugar).
- Se a organização for interrompida exatamente entre mover um arquivo e gravar sua linha, esse arquivo não será desfeito (fica no destino, sem perda).

## Deixado para quem implementar

- Como estruturar o parsing do subcomando mantendo a forma atual sem subcomando (ex.: despachar manualmente quando `argv[1] == "desfazer"`, ou subparsers com padrão). Requisito: `sortsafe --help` deve mencionar o `desfazer`, e `sortsafe desfazer --help` deve ter ajuda própria.
- Nomes internos de funções e tipos, e se o código fica em `core.py` ou num módulo novo.
- Mensagens exatas de erro de validação do registro (em português, claras sobre o motivo).

## Decisões tomadas por mim (Claude), para revisão

- Formato JSON Lines incremental, um arquivo por execução, com a marcação de desfeito como última linha.
- Registro criado só a partir do primeiro arquivo movido.
- Marcar como desfeito mesmo com arquivos pulados (a pilha sempre avança).
- As validações de segurança acima (dono, permissões, `de` diretamente na origem, `para` dentro do destino).
- Código de saída `1` quando houver não encontrados.
- Modos `0o700`/`0o600` para `.sortsafe/` e registros; checagem de pastas-link no caminho de `para`; rejeição de `..`; `lexists` para links organizados.
- Barra de progresso no desfazer com a mesma regra da organização (só quando `stdout` é terminal).

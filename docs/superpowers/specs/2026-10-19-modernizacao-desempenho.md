# Desempenho: linha de base e perfil (etapa 3)

## Máquina e método

- Mac com Apple M5 (10 núcleos, 16 GB), macOS 27.0.1, APFS (volume de dados), Python 3.14.5.
- `scripts/benchmark.py`: 10.000 arquivos de 1 byte (`.txt`, `.png`, `.pdf`, `.zip`, `.xyz`), modo híbrido,
  origem e destino no mesmo disco, `XDG_STATE_HOME` temporário, mediana de 5 repetições
  (origem recriada a cada uma). Duas rodadas alternadas por commit.
- O script imprime `sortsafe.__file__` para confirmar qual pacote foi medido.

## Linha de base

| Commit | dry-run (rodada 1 / 2) | real (rodada 1 / 2) |
| --- | --- | --- |
| `68f7a8f` (`main` antes da refatoração) | 0,222 s / 0,222 s (45.061 / 45.109 arq/s) | 2,911 s / 2,904 s (3.436 / 3.444 arq/s) |
| `HEAD` (fim da etapa 2) | 0,228 s / 0,232 s (43.907 / 43.167 arq/s) | 2,931 s / 2,909 s (3.412 / 3.437 arq/s) |

Diferença do `HEAD` sobre a base: dry-run +2,7% (média das rodadas), real +0,4%. Ambas abaixo do limiar de 5%,
então não há regressão a investigar; a etapa 2 não custou desempenho mensurável.

## Perfil do `HEAD` (execução real, `cProfile`, 15 primeiras por tempo acumulado)

O `cProfile` infla o total (3,86 s contra 2,9 s sem perfil), mas as proporções servem.

| Função | chamadas | acumulado (s) |
| --- | --- | --- |
| `benchmark.run_new` | 1 | 3,861 |
| `organize.organize` | 1 | 3,858 |
| `organize._process_file` | 10000 | 3,785 |
| `organize._move_file` | 10000 | 3,648 |
| `fs.move_to_free_path` | 10000 | 2,399 |
| `fs.move_without_overwrite` | 10000 | 2,391 |
| `posix.link` | 10000 | 2,114 |
| `fs.make_real_dirs` | 10000 | 0,568 |
| `str.join` | 120037 | 0,334 |
| `log.printable` | 20000 | 0,330 |
| `pathlib.Path.unlink` | 10000 | 0,273 |
| `posix.unlink` | 10000 | 0,272 |
| `log.printable` (genexpr) | 2088000 | 0,217 |
| `logging.info` | 10002 | 0,208 |
| `logging._log` | 10002 | 0,200 |

## Leitura e candidatas

- `posix.link` consome cerca de 55% do total: é a criação atômica do alvo, garantia central do projeto
  (sem sobrescrever). Não é candidata.
- `posix.unlink` (7%) é a segunda metade do "mover" por hard link. Não é candidata.
- `make_real_dirs` (15%): confere cada pasta de categoria/data (`is_symlink`/`is_dir`) a cada arquivo.
  Candidata: não reconferir pastas já validadas no lote. Só entra se houver como continuar recusando uma
  pasta trocada por link no meio do lote; sem essa garantia, descartada. Estimativa: até 10% do total,
  no limite do critério.
- `printable` (cerca de 9%, por duas chamadas por arquivo, com um gerador caractere a caractere): candidata
  de baixo risco, com caminho rápido para nomes sem caracteres de controle (`str.isprintable` ou
  expressão regular). Estimativa: 5 a 8% do total, abaixo do critério isolada; pode valer em conjunto.
- Consultas por arquivo (`is_file`, `stat`, `lexists`) não aparecem entre as 15 primeiras; reaproveitar
  `os.scandir`/`Path.info` tende a render pouco. Estimativa: abaixo de 3%.

Nenhuma otimização foi aplicada nesta task; o critério (pelo menos 10% no benchmark, sem mudar
comportamento) será aplicado a cada candidata.

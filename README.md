# Organizador de arquivos

CLI em Python para organizar os arquivos que estão diretamente dentro de uma pasta. Por segurança, subpastas não são percorridas e arquivos ocultos (como `.DS_Store`) são ignorados.

## Instalação e desenvolvimento

Requer Python 3.11+ e [uv](https://docs.astral.sh/uv/).

```bash
uv sync --all-groups
uv run organizador --help
```

## Uso

```bash
uv run organizador --origem ~/Downloads --destino ~/Organizados --modo hibrido
uv run organizador --origem ~/Downloads --destino ~/Organizados --modo tipo --dry-run
uv run organizador --modo data
```

Modos: `tipo` cria pastas como `Imagens/`; `data` cria `AAAA/MM/`; `hibrido` cria `Tipo/AAAA/MM/` (padrão). Se origem ou destino forem omitidos, o programa pergunta os caminhos. O destino é criado automaticamente.

O organizador rejeita destino igual ou interno à origem. Em colisões, preserva o arquivo existente e escolhe nomes como `arquivo (1).ext`; um arquivo existente nunca é sobrescrito, nem se surgir no destino durante a execução. A data usa a última modificação do arquivo. A simulação não move os arquivos, registra as ações no log persistente `organizador.log` dentro do destino e preserva o contador de ações simuladas.

## Qualidade

```bash
uv run pytest
uv run ruff check .
uv run pyright
```

## Licença

Distribuído sob a licença MIT. Veja [LICENSE](LICENSE).

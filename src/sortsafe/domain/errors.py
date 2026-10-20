"""Erros do domínio."""

from pathlib import Path


class OrganizerError(ValueError):
    """Erro de validação dos caminhos ou opções."""


class NothingToUndoError(OrganizerError):
    """Não há execução pendente para desfazer no destino."""

    def __init__(self, destination: Path) -> None:
        super().__init__(f"Nada para desfazer em {destination}.")

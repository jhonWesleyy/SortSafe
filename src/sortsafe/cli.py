"""Interface CLI do SortSafe."""

import argparse
import sys
from pathlib import Path

from sortsafe import __version__
from sortsafe.domain.categories import Mode
from sortsafe.domain.errors import OrganizerError
from sortsafe.log import printable
from sortsafe.organize import OrganizerOptions, organize
from sortsafe.undo import undo


def show_progress(current: int, total: int, width: int = 30) -> None:
    fraction = current / total if total else 1.0
    filled = int(width * fraction)
    print(f"\r[{('#' * filled) + ('-' * (width - filled))}] {current}/{total}", end="", flush=True)
    if current == total:
        print()


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="sortsafe",
        description="Organize arquivos por tipo, data ou tipo/ano/mês.",
        epilog="Para reverter a última organização: sortsafe desfazer --destino PASTA",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("--origem", type=Path, help="Pasta de origem; se omitida, será solicitada.")
    parser.add_argument(
        "--destino", type=Path, help="Pasta de destino; se omitida, será solicitada."
    )
    parser.add_argument(
        "--modo",
        choices=[mode.value for mode in Mode],
        help="Estrutura criada no destino. tipo: Categoria/; data: AAAA/MM/; "
        "hibrido: Categoria/AAAA/MM/ (padrão, se as regras não definirem outro).",
    )
    parser.add_argument(
        "--regras",
        type=Path,
        help="Arquivo de regras (TOML); padrão: sortsafe.toml no destino, se existir.",
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="Mostra e registra ações sem mover arquivos."
    )
    return parser


def _undo_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="sortsafe desfazer",
        description="Devolve à origem os arquivos da organização mais recente ainda não desfeita "
        "nesse destino. Repetir o comando volta mais um passo.",
    )
    parser.add_argument(
        "--destino", type=Path, help="Pasta de destino organizada; se omitida, será solicitada."
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="Mostra e registra o que seria devolvido."
    )
    return parser


def _ask_path(label: str) -> Path:
    answer = input(f"{label}: ").strip()
    if not answer:
        raise OrganizerError(f"{label} não informada.")
    return Path(answer).expanduser()


def _main_undo(argv: list[str]) -> int:
    args = _undo_parser().parse_args(argv)
    try:
        destination = args.destino or _ask_path("Pasta de destino")
        summary = undo(
            destination,
            dry_run=args.dry_run,
            on_progress=show_progress if sys.stdout.isatty() else None,
        )
    except EOFError, KeyboardInterrupt:
        print("\nOperação cancelada.", file=sys.stderr)
        return 130
    except (OrganizerError, OSError) as exc:
        print(f"Erro: {exc}", file=sys.stderr)
        return 2
    missing, failed = len(summary.not_found), len(summary.failed)
    if summary.dry_run:
        print(
            f"Simulação: {summary.returned} arquivos seriam devolvidos, {missing} não encontrados."
        )
    else:
        print(
            f"Desfeito: {summary.returned} arquivos devolvidos, {missing} não encontrados, "
            f"{failed} falhas."
        )
    print(f"Origem: {printable(summary.source)}")
    for path in summary.not_found:
        print(f"Não encontrado: {printable(path)}")
    for path in summary.failed:
        print(f"Falha: {printable(path)}")
    print(f"Log: {destination.expanduser().resolve() / 'sortsafe.log'}")
    if summary.mark_error:
        print(
            f"Aviso: não foi possível marcar a execução como desfeita ({summary.mark_error}). "
            "Rodar o desfazer de novo conclui a marcação; os arquivos já devolvidos aparecerão "
            "como não encontrados.",
            file=sys.stderr,
        )
    return 1 if summary.not_found or summary.failed or summary.mark_error else 0


def main(argv: list[str] | None = None) -> int:
    """Ponto de entrada; `argv` sem o nome do programa (padrão: `sys.argv[1:]`)."""
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["desfazer"]:
        return _main_undo(argv[1:])
    args = _parser().parse_args(argv)
    try:
        source = args.origem or _ask_path("Pasta de origem")
        destination = args.destino or _ask_path("Pasta de destino")
        summary = organize(
            OrganizerOptions(
                source,
                destination,
                Mode(args.modo) if args.modo else None,
                args.dry_run,
                rules_path=args.regras,
            ),
            on_progress=show_progress if sys.stdout.isatty() else None,
        )
    except EOFError, KeyboardInterrupt:
        print("\nOperação cancelada.", file=sys.stderr)
        return 130
    except (OrganizerError, OSError) as exc:
        print(f"Erro: {exc}", file=sys.stderr)
        return 2
    if args.dry_run:
        action, count = "simulados", summary.skipped
    else:
        action, count = "movidos", summary.moved
    in_place = f"{summary.already_in_place} já organizados, " if summary.already_in_place else ""
    print(
        f"Concluído: {summary.total} arquivos, {count} {action}, {in_place}{summary.failed} falhas."
    )
    if summary.rules:
        print(f"Regras: {printable(summary.rules)}")
    print(f"Log: {destination.expanduser().resolve() / 'sortsafe.log'}")
    return 1 if summary.failed else 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Interface CLI do SortSafe."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from sortsafe import __version__
from sortsafe.core import Mode, OrganizerError, OrganizerOptions, organize


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="sortsafe",
        description="Organize arquivos por tipo, data ou tipo/ano/mês.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("--origem", type=Path, help="Pasta de origem; se omitida, será solicitada.")
    parser.add_argument(
        "--destino", type=Path, help="Pasta de destino; se omitida, será solicitada."
    )
    parser.add_argument(
        "--modo",
        choices=[mode.value for mode in Mode],
        default=Mode.HYBRID.value,
        help="Estrutura criada no destino. tipo: Categoria/; data: AAAA/MM/; "
        "hibrido: Categoria/AAAA/MM/ (padrão).",
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="Mostra e registra ações sem mover arquivos."
    )
    return parser


def _ask_path(label: str) -> Path:
    answer = input(f"{label}: ").strip()
    if not answer:
        raise OrganizerError(f"{label} não informada.")
    return Path(answer).expanduser()


def main() -> int:
    args = _parser().parse_args()
    try:
        source = args.origem or _ask_path("Pasta de origem")
        destination = args.destino or _ask_path("Pasta de destino")
        summary = organize(
            OrganizerOptions(source, destination, Mode(args.modo), args.dry_run),
            progress=sys.stdout.isatty(),
        )
    except (EOFError, KeyboardInterrupt):
        print("\nOperação cancelada.", file=sys.stderr)
        return 130
    except (OrganizerError, OSError) as exc:
        print(f"Erro: {exc}", file=sys.stderr)
        return 2
    if args.dry_run:
        action, count = "simulados", summary.skipped
    else:
        action, count = "movidos", summary.moved
    print(f"Concluído: {summary.total} arquivos, {count} {action}, {summary.failed} falhas.")
    print(f"Log: {destination.expanduser().resolve() / 'sortsafe.log'}")
    return 1 if summary.failed else 0


if __name__ == "__main__":
    raise SystemExit(main())

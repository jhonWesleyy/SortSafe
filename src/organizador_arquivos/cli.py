"""Interface CLI do organizador."""

from __future__ import annotations

import argparse
from pathlib import Path

from organizador_arquivos import __version__
from organizador_arquivos.core import Mode, OrganizerError, OrganizerOptions, organize


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="organizador",
        description="Organize arquivos por tipo, data ou tipo/ano/mês.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("--origem", type=Path, help="Pasta de origem; se omitida, será solicitada.")
    parser.add_argument(
        "--destino", type=Path, help="Pasta de destino; se omitida, será solicitada."
    )
    parser.add_argument("--modo", choices=[mode.value for mode in Mode], default=Mode.HYBRID.value)
    parser.add_argument(
        "--dry-run", action="store_true", help="Mostra e registra ações sem mover arquivos."
    )
    return parser


def main() -> int:
    args = _parser().parse_args()
    source = args.origem or Path(input("Pasta de origem: ").strip()).expanduser()
    destination = args.destino or Path(input("Pasta de destino: ").strip()).expanduser()
    try:
        summary = organize(
            OrganizerOptions(source, destination, Mode(args.modo), args.dry_run),
        )
    except (OrganizerError, OSError) as exc:
        print(f"Erro: {exc}")
        return 2
    if args.dry_run:
        action, count = "simulados", summary.skipped
    else:
        action, count = "movidos", summary.moved
    print(f"Concluído: {summary.total} arquivos, {count} {action}, {summary.failed} falhas.")
    print(f"Log: {destination.expanduser().resolve() / 'organizador.log'}")
    return 1 if summary.failed else 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Benchmark do SortSafe: mede `organize` real e em dry-run numa origem com muitos arquivos.

Funciona contra o código antigo (`sortsafe.core`) e o novo (`sortsafe.organize`).
Uso: uv run python scripts/benchmark.py [--files N] [--repeat R] [--src CAMINHO] [--profile]
"""

import argparse
import cProfile
import os
import pstats
import statistics
import sys
import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

EXTENSIONS = (".txt", ".png", ".pdf", ".zip", ".xyz")


def make_source(source: Path, count: int) -> None:
    source.mkdir(parents=True)
    for index in range(count):
        (source / f"arquivo_{index:06d}{EXTENSIONS[index % len(EXTENSIONS)]}").write_bytes(b"x")


def load_runner() -> Callable[[Path, Path, bool], object]:
    """Devolve a função que executa uma organização, na API disponível (nova ou antiga)."""
    try:
        from sortsafe.domain.categories import Mode
        from sortsafe.organize import OrganizerOptions, organize

        def run_new(source: Path, destination: Path, dry_run: bool) -> object:
            return organize(OrganizerOptions(source, destination, Mode.HYBRID, dry_run))

        return run_new
    except ImportError:
        # A API antiga (commit 68f7a8f e anteriores), usada como linha de base; sem tipos aqui.
        from sortsafe import core  # pyright: ignore[reportAttributeAccessIssue, reportUnknownVariableType]

        old = cast(Any, core)

        def run_old(source: Path, destination: Path, dry_run: bool) -> object:
            options = old.OrganizerOptions(source, destination, old.Mode.HYBRID, dry_run)
            return old.organize(options, progress=False)

        return run_old


def timed(
    run: Callable[[Path, Path, bool], object], base: Path, count: int, dry_run: bool
) -> float:
    source, destination = base / "origem", base / "destino"
    make_source(source, count)
    start = time.perf_counter()
    run(source, destination, dry_run)
    return time.perf_counter() - start


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--files", type=int, default=10000)
    parser.add_argument("--repeat", type=int, default=3)
    parser.add_argument("--src", type=Path)
    parser.add_argument("--profile", action="store_true")
    args = parser.parse_args()

    if args.src is not None:
        sys.path.insert(0, str(args.src.resolve()))
    with tempfile.TemporaryDirectory() as state:
        os.environ["XDG_STATE_HOME"] = state
        import sortsafe

        print(f"sortsafe: {sortsafe.__file__}")
        run = load_runner()

        if args.profile:
            with tempfile.TemporaryDirectory() as tmp:
                source, destination = Path(tmp) / "origem", Path(tmp) / "destino"
                make_source(source, args.files)
                profiler = cProfile.Profile()
                profiler.runcall(run, source, destination, False)
            pstats.Stats(profiler).sort_stats("cumulative").print_stats(15)
            return

        for label, dry_run in (("dry-run", True), ("real", False)):
            times: list[float] = []
            for _ in range(args.repeat):
                with tempfile.TemporaryDirectory() as tmp:
                    times.append(timed(run, Path(tmp), args.files, dry_run))
            median = statistics.median(times)
            print(f"{label}: mediana {median:.3f}s, {args.files / median:.0f} arquivos/s")


if __name__ == "__main__":
    main()

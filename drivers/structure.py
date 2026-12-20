"""Measures the structure of the queries with Schlandals (`schlandals.structure`), one CSV line
per query: the measures of the existential graph left by preprocessing (its size, and the width of
the order of the BEAM_FRONTIER branching), and the time they took.

    python drivers/structure.py [--families f1,f2] [--limit N] [--out structure.csv]

Run it with a Python that has the schlandals package, for instance the one of a build of the
benchmarks (`.cache/builds/<key>/<commit>/.venv/bin/python`).
"""

import argparse
import csv
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import schlandals  # noqa: E402

from bench import ROOT, families  # noqa: E402

MEASURES = ["distributions", "existential_variables", "clauses", "sweep_width"]


def measure(queries, cache):
    """A row per query: its id, family, measures (empty if preprocessing finds it unsatisfiable)
    and the seconds they took"""
    for q in queries:
        path, text = families.prepare(q, "native", cache)
        problem, weights = schlandals.read(path, text)
        start = time.perf_counter()
        s = schlandals.structure(problem, weights) or {}
        yield {"id": q.id, "family": q.family, **{m: s.get(m, "") for m in MEASURES},
               "seconds": round(time.perf_counter() - start, 4)}


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--families", help="comma-separated families (all by default)")
    parser.add_argument("--limit", type=int, help="the first N queries of each family only")
    parser.add_argument("--out", default="structure.csv")
    args = parser.parse_args(argv)
    queries = []
    for family in args.families.split(",") if args.families else families.names():
        qs = families.queries([family])
        queries.extend(qs[: args.limit] if args.limit else qs)
    with open(args.out, "w", newline="") as f:
        writer = csv.DictWriter(f, ["id", "family", *MEASURES, "seconds"])
        writer.writeheader()
        for row in measure(queries, os.path.join(ROOT, ".cache")):
            writer.writerow(row)
    print(args.out)


if __name__ == "__main__":
    sys.exit(main())

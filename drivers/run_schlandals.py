"""Runs one query with Schlandals, through its Python API, and prints one JSON line.

    python drivers/run_schlandals.py <input> <query> [--branching in|out|beam] [--caching hybrid|...]
        [--epsilon E] [--lds] [--approximate-subproblems] [--clause-learning] [--memory-limit MB]

The line has the value (the estimate of the search), the bounds, the time to read the input and
the time of the search (in seconds), the statistics of the search from the data log, and the
version of Schlandals. The runner measures the wall-clock time of the whole process itself.
"""

import argparse
import json
import os
import sys
import tempfile
import time

import schlandals


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("input")
    parser.add_argument("query")
    parser.add_argument("--branching", choices=["in", "out", "beam"], default="in")
    parser.add_argument("--caching", choices=["hybrid", "omit-binary", "omit-implicit"], default="hybrid")
    parser.add_argument("--epsilon", type=float, default=0.0)
    parser.add_argument("--lds", action="store_true")
    parser.add_argument("--approximate-subproblems", action="store_true")
    parser.add_argument("--clause-learning", action="store_true")
    parser.add_argument("--memory-limit", type=int, help="megabytes for the cache: emptied beyond (none)")
    args = parser.parse_args(argv)
    config = schlandals.SearchConfig(
        branching={
            "in": schlandals.Branching.MIN_IN_DEGREE,
            "out": schlandals.Branching.MIN_OUT_DEGREE,
            "beam": schlandals.Branching.BEAM_FRONTIER,
        }[args.branching],
        caching={
            "hybrid": schlandals.Caching.HYBRID,
            "omit-binary": schlandals.Caching.OMIT_BINARY,
            "omit-implicit": schlandals.Caching.OMIT_IMPLICIT,
        }[args.caching],
        epsilon=args.epsilon,
        lds=args.lds,
        approximate_subproblems=args.approximate_subproblems,
        clause_learning=args.clause_learning,
        memory_limit=args.memory_limit,
    )
    start = time.perf_counter()
    problem, weights = schlandals.read(args.input, args.query)
    read = time.perf_counter() - start
    with tempfile.TemporaryDirectory() as directory:
        log = os.path.join(directory, "log.jsonl")
        schlandals.set_data_log(log)
        start = time.perf_counter()
        solution = schlandals.solve(problem, weights, config=config)
        solve = time.perf_counter() - start
        schlandals.set_data_log(None)
        events = [json.loads(line) for line in open(log) if line.strip()]
    stats = next((e for e in reversed(events) if e.get("event") == "search"), {})
    stats = {k: v for k, v in stats.items() if k not in ("event", "lower_bound", "upper_bound", "elapsed_s")}
    print(json.dumps({
        "value": solution.estimate,
        "lower": solution.lower,
        "upper": solution.upper,
        "read_s": read,
        "solve_s": solve,
        "stats": stats,
        "version": schlandals.__version__,
    }))


if __name__ == "__main__":
    sys.exit(main())

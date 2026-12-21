"""Runs one query with ProbLog and prints one JSON line.

    python drivers/run_problog.py <input.graph> "<source> <t1> ... <tk>"

ProbLog 2 (Fierens et al., "Inference and learning in probabilistic logic programs using weighted
Boolean formulas", TPLP 2015) grounds the program, then compiles it into a decision diagram (an SDD
with PySDD, its default) to compute the probability of the query. The graph is a program of one
probabilistic fact per edge, the links it gives (both ways if undirected), the nodes reached from
the source, and the query that every target is reached; the value printed is one minus its
probability, the probability that the source does not reach every target.
"""

import json
import sys
import time
import warnings

from graph_input import read


def program(directed, edges, source, targets):
    """The ProbLog program of a query"""
    lines = []
    for i, (u, v, p) in enumerate(edges):
        lines.append(f"{p!r}::e({i}).")
        lines.append(f"link('{u}', '{v}') :- e({i}).")
        if not directed:
            lines.append(f"link('{v}', '{u}') :- e({i}).")
    lines.append(f"reach('{source}').")
    lines.append("reach(Y) :- reach(X), link(X, Y).")
    lines.append("all :- " + ", ".join(f"reach('{t}')" for t in targets) + ".")
    lines.append("query(all).")
    return "\n".join(lines) + "\n"


def main(argv=None):
    path, query = (argv or sys.argv[1:])[:2]
    directed, edges, source, targets = read(path, query)
    warnings.filterwarnings("ignore")
    from problog import get_evaluatable
    from problog.program import PrologString

    start = time.perf_counter()
    result = get_evaluatable().create_from(PrologString(program(directed, edges, source, targets))).evaluate()
    value = 1.0 - next(iter(result.values()))
    print(json.dumps({"value": value, "solve_s": time.perf_counter() - start}))


if __name__ == "__main__":
    sys.exit(main())

"""Runs one query with Graphillion and prints one JSON line.

    python drivers/run_graphillion.py <input.graph> "<source> <t1> ... <tk>"

Graphillion (Inoue, Iwashita, Kawahara, Minato, "Graphillion: software library for very large sets
of labeled graphs", STTT 2016) computes the K-terminal reliability of a graph by frontier-based
search on decision diagrams (`GraphSet.reliability`, on TdZdd): the probability that the source and
every target are connected. The value printed is one minus it, the probability that the source
does not reach every target. Graphillion takes undirected graphs without parallel edges: parallel
edges are merged into one, up with probability 1 - prod(1 - p), which leaves the connectivity of
every subgraph with the same probability. The order of the edges is Graphillion's default
(`greedy`).
"""

import json
import sys
import time

from graph_input import read


def main(argv=None):
    path, query = (argv or sys.argv[1:])[:2]
    directed, edges, source, targets = read(path, query)
    if directed:
        raise SystemExit("Graphillion takes undirected graphs only")
    down = {}
    for u, v, p in edges:
        if u != v:
            key = (u, v) if (v, u) not in down else (v, u)
            down[key] = down.get(key, 1.0) * (1.0 - p)
    from graphillion import GraphSet

    start = time.perf_counter()
    terminals = [source, *[t for t in targets if t != source]]
    vertices = {x for e in down for x in e}
    if len(terminals) == 1:
        value = 0.0
    elif not set(terminals) <= vertices:
        value = 1.0
    else:
        GraphSet.set_universe(list(down))
        value = 1.0 - GraphSet.reliability({e: 1.0 - q for e, q in down.items()}, terminals)
    print(json.dumps({"value": value, "solve_s": time.perf_counter() - start}))


if __name__ == "__main__":
    sys.exit(main())

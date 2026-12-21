"""Writes queries.csv: the queries of the Gridkit power grids of instances/.

Each graph gets, drawn at random among its nodes:

- 5 two-terminal queries (`<i>`): a source and a target (fewer if it has fewer than 10 nodes);
- 2 K-terminal queries for K = 5 (`k5-<i>`) and for K = 10 (`k10-<i>`): a source and K targets
  (none if it has fewer than K + 1 nodes).

The value of a query is the probability that the source does not reach all its targets. The
output is committed: the queries of a family never change, so that results stay comparable. The
random draws of each graph are seeded by its name (and by K), so adding graphs or values of K
leaves the other queries as they are.

    python families/gridkit/make_queries.py

Ported from make_schlandals_benchmarks.py of probabilistic-graph-benchmarks.
"""

import hashlib
import os
import random

HERE = os.path.dirname(os.path.abspath(__file__))
SEED = 697458
PAIRS = 5
TERMINALS = {5: 2, 10: 2}  # K: the number of K-terminal queries per graph


def nodes(path):
    """The nodes of a graph, in the order of their first appearance"""
    tokens = open(path).read().split()
    seen = {}
    for i in range(1, len(tokens), 3):
        seen.setdefault(tokens[i])
        seen.setdefault(tokens[i + 1])
    return list(seen)


def graph_queries(graph, name):
    """The (id suffix, query) of a graph of nodes `graph`, seeded by `name`"""
    result = []
    shuffled = list(graph)
    random.Random(f"{SEED}/{name}").shuffle(shuffled)
    for i in range(min(PAIRS, len(shuffled) // 2)):
        result.append((str(i), f"{shuffled[2 * i]} {shuffled[2 * i + 1]}"))
    for k, count in TERMINALS.items():
        if len(graph) < k + 1:
            continue
        rng = random.Random(f"{SEED}/k{k}/{name}")
        for i in range(count):
            result.append((f"k{k}-{i}", " ".join(rng.sample(graph, k + 1))))
    return result


def main():
    lines = ["id,file,query,sha256"]
    root = os.path.join(HERE, "instances")
    for region in sorted(os.listdir(root)):
        for name in sorted(os.listdir(os.path.join(root, region))):
            path = os.path.join(root, region, name)
            digest = hashlib.sha256(open(path, "rb").read()).hexdigest()
            stem = name[: -len(".graph")]
            for suffix, query in graph_queries(nodes(path), f"{region}/{name}"):
                lines.append(f"gridkit/{region}/{stem}/{suffix},instances/{region}/{name},{query},{digest}")
    with open(os.path.join(HERE, "queries.csv"), "w") as f:
        f.write("\n".join(lines) + "\n")
    print(f"{len(lines) - 1} queries")


if __name__ == "__main__":
    main()

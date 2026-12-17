"""Writes queries.csv: the queries of the probabilistic graphs of instances/.

Each query is a pair of distinct nodes of a graph, drawn at random: the probability that the
source does not reach the target. A graph gets 5 pairs (fewer if it has fewer than 10 nodes).
The output is committed: the queries of a family never change, so that results stay comparable.
The random draws of each graph are seeded by its name, so adding graphs leaves the queries of the
others as they are.

    python families/probabilistic-graphs/make_queries.py

Ported from make_schlandals_benchmarks.py of probabilistic-graph-benchmarks.
"""

import hashlib
import os
import random

HERE = os.path.dirname(os.path.abspath(__file__))
SEED = 697458
PAIRS = 5


def nodes(path):
    """The nodes of a graph, in the order of their first appearance"""
    tokens = open(path).read().split()
    seen = {}
    for i in range(1, len(tokens), 3):
        seen.setdefault(tokens[i])
        seen.setdefault(tokens[i + 1])
    return list(seen)


def main():
    lines = ["id,file,query,sha256"]
    root = os.path.join(HERE, "instances")
    for region in sorted(os.listdir(root)):
        for name in sorted(os.listdir(os.path.join(root, region))):
            path = os.path.join(root, region, name)
            digest = hashlib.sha256(open(path, "rb").read()).hexdigest()
            graph = nodes(path)
            rng = random.Random(f"{SEED}/{region}/{name}")
            rng.shuffle(graph)
            stem = name[: -len(".graph")]
            for i in range(min(PAIRS, len(graph) // 2)):
                query = f"{graph[2 * i]} {graph[2 * i + 1]}"
                lines.append(f"pg/{region}/{stem}/{i},instances/{region}/{name},{query},{digest}")
    with open(os.path.join(HERE, "queries.csv"), "w") as f:
        f.write("\n".join(lines) + "\n")
    print(f"{len(lines) - 1} queries")


if __name__ == "__main__":
    main()

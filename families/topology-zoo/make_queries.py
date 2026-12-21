"""Writes queries.csv: the queries of the Internet Topology Zoo graphs of instances/.

The same queries as the Gridkit family (`families/gridkit/make_queries.py`), drawn the same way:
5 two-terminal queries (`<i>`) and 2 K-terminal queries for K = 5 (`k5-<i>`) and K = 10
(`k10-<i>`) per graph, seeded by the name of the graph.

    python families/topology-zoo/make_queries.py
"""

import hashlib
import importlib.util
import os

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location("gridkit_queries", os.path.join(HERE, "..", "gridkit", "make_queries.py"))
gridkit = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gridkit)


def main():
    lines = ["id,file,query,sha256"]
    root = os.path.join(HERE, "instances")
    for name in sorted(os.listdir(root)):
        path = os.path.join(root, name)
        digest = hashlib.sha256(open(path, "rb").read()).hexdigest()
        stem = name[: -len(".graph")]
        for suffix, query in gridkit.graph_queries(gridkit.nodes(path), f"topology-zoo/{name}"):
            lines.append(f"topology-zoo/{stem}/{suffix},instances/{name},{query},{digest}")
    with open(os.path.join(HERE, "queries.csv"), "w") as f:
        f.write("\n".join(lines) + "\n")
    print(f"{len(lines) - 1} queries")


if __name__ == "__main__":
    main()

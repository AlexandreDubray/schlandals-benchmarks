"""Converts the GraphML files of the Internet Topology Zoo to instances/<name>.graph.

Each network becomes an undirected graph: its largest connected component, without self-loops,
with its parallel links kept as separate edges (they are separate physical links). Every edge has
the probability 0.875 of being up (a failure probability of 0.125, as in Duenas-Osorio, Meel,
Paredes and Vardi, AAAI 2017). Run it on a checkout of https://github.com/mroughan/InternetTopologyZoo
at the commit given in SOURCES.md; the output is committed.

    python families/topology-zoo/convert.py <InternetTopologyZoo>/graphml
"""

import os
import sys
import xml.etree.ElementTree as ElementTree

HERE = os.path.dirname(os.path.abspath(__file__))
UP = "0.875"


def read_graphml(path):
    """(nodes, edges) of a GraphML file: the node ids in their order, and the (source, target)
    of each edge"""
    root = ElementTree.parse(path).getroot()
    graph = next(e for e in root.iter() if e.tag.endswith("}graph") or e.tag == "graph")
    nodes = [e.get("id") for e in graph if e.tag.endswith("node")]
    edges = [(e.get("source"), e.get("target")) for e in graph if e.tag.endswith("edge")]
    return nodes, edges


def largest_component(nodes, edges):
    """The edges of the largest connected component, without self-loops, in their order (the
    first such component in the order of the nodes on a tie)"""
    edges = [(u, v) for u, v in edges if u != v]
    neighbours = {n: [] for n in nodes}
    for u, v in edges:
        neighbours[u].append(v)
        neighbours[v].append(u)
    best, seen = set(), set()
    for start in nodes:
        if start in seen:
            continue
        component, stack = {start}, [start]
        while stack:
            for other in neighbours[stack.pop()]:
                if other not in component:
                    component.add(other)
                    stack.append(other)
        seen |= component
        if len(component) > len(best):
            best = component
    return [(u, v) for u, v in edges if u in best]


def convert(path):
    """The .graph text of a GraphML file"""
    nodes, edges = read_graphml(path)
    kept = largest_component(nodes, edges)
    return "UNDIRECTED\n" + "".join(f"{u} {v} {UP}\n" for u, v in kept)


def main(argv=None):
    source = (argv or sys.argv[1:])[0]
    out = os.path.join(HERE, "instances")
    os.makedirs(out, exist_ok=True)
    count = 0
    for name in sorted(os.listdir(source)):
        if name.endswith(".graphml"):
            text = convert(os.path.join(source, name))
            if text.count("\n") > 1:
                with open(os.path.join(out, name[: -len(".graphml")] + ".graph"), "w") as f:
                    f.write(text)
                count += 1
    print(f"{count} graphs")


if __name__ == "__main__":
    sys.exit(main())

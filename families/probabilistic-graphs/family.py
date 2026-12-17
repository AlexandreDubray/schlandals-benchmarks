"""The probabilistic graphs: how a query becomes the input of each solver.

The value of a query is the probability that the source does NOT reach the target. Every solver
gets the graph pruned to the edges that can be on a path from the source to the target: in a
directed graph, the edges (u, v) with u reachable from the source and v reaching the target; in an
undirected one, the edges of the connected component of the source. The other edges are on no
path, so their presence changes nothing; Schlandals leaves them out by its propagation, so pruning
before every solver keeps the comparison fair. If the source cannot reach the target at all, the
graph is kept whole (a format needs the two nodes in some edge).

The formats (see `bench.families`):

- `native`: the pruned graph in the .graph format, and the query, as `schlandals.read` takes them;
- `mcc-pwmc`: one variable per edge, of weights p and 1 - p, one per node, projected away, and the
  clauses v <- u, e of each edge (both ways if undirected), the source and not the target, in the
  format of the Model Counting Competition (projected weighted model counting).
"""

VERSION = 1


def read_graph(path):
    """(directed, [(u, v, p)]) of a .graph file"""
    tokens = open(path).read().split()
    if tokens[0] not in ("DIRECTED", "UNDIRECTED"):
        raise ValueError(f"{path}: the first word must be DIRECTED or UNDIRECTED")
    edges = [(tokens[i], tokens[i + 1], tokens[i + 2]) for i in range(1, len(tokens), 3)]
    return tokens[0] == "DIRECTED", edges


def _closure(start, neighbours):
    seen, stack = {start}, [start]
    while stack:
        node = stack.pop()
        for other in neighbours.get(node, ()):
            if other not in seen:
                seen.add(other)
                stack.append(other)
    return seen


def prune(path, query):
    """(directed, the edges of the graph of `path` that can be on a path from the source to the
    target of `query`, in their order), all of them if there is no such path"""
    directed, edges = read_graph(path)
    source, target = query.split()
    forward, backward = {}, {}
    for u, v, _ in edges:
        forward.setdefault(u, []).append(v)
        backward.setdefault(v, []).append(u)
        if not directed:
            forward.setdefault(v, []).append(u)
            backward.setdefault(u, []).append(v)
    reached = _closure(source, forward)
    if target not in reached:
        return directed, edges
    reaching = _closure(target, backward)
    if directed:
        kept = [e for e in edges if e[0] in reached and e[1] in reaching]
    else:
        kept = [e for e in edges if e[0] in reached]
    return directed, kept


def native(path, query, out):
    """The pruned graph, written to `out`.graph, and the query"""
    directed, edges = prune(path, query)
    target = out + ".graph"
    with open(target, "w") as f:
        f.write("DIRECTED\n" if directed else "UNDIRECTED\n")
        f.write("".join(f"{u} {v} {p}\n" for u, v, p in edges))
    return target, query


def mcc_pwmc(path, query, out):
    """The pruned graph as a projected weighted model counting problem, written to `out`.cnf, in
    the format of the Model Counting Competition (2021 on): the variable of each edge first,
    weighted p (present) and 1 - p (absent), then the variable of each node, true if the source
    reaches it, projected away"""
    directed, edges = prune(path, query)
    source, target = query.split()
    names = {}
    for u, v, _ in edges:
        names.setdefault(u, len(names))
        names.setdefault(v, len(names))
    node = {n: len(edges) + 1 + i for n, i in names.items()}
    clauses = []
    for e, (u, v, _) in enumerate(edges, 1):
        clauses.append(f"{-node[u]} {-e} {node[v]} 0")
        if not directed:
            clauses.append(f"{-node[v]} {-e} {node[u]} 0")
    clauses.append(f"{node[source]} 0")
    clauses.append(f"{-node[target]} 0")
    lines = [f"p cnf {len(edges) + len(names)} {len(clauses)}", "c t pwmc"]
    lines.append("c p show " + " ".join(str(e) for e in range(1, len(edges) + 1)) + " 0")
    for e, (_, _, p) in enumerate(edges, 1):
        lines.append(f"c p weight {e} {p} 0")
        lines.append(f"c p weight {-e} {1 - float(p)!r} 0")
    target_file = out + ".cnf"
    with open(target_file, "w") as f:
        f.write("\n".join(lines + clauses) + "\n")
    return target_file, query


# `mcc` is the input of the solvers of the Model Counting Competition (d4, Ganak)
FORMATS = {"native": native, "mcc-pwmc": mcc_pwmc, "mcc": mcc_pwmc}

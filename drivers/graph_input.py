"""Reading a query on a .graph file, for the drivers of the solvers that take graphs."""


def read(path, query):
    """(directed, [(u, v, p)], source, [targets]) of a .graph file and a query 'source t1 ... tk'
    (the targets without repetition)"""
    tokens = open(path).read().split()
    if tokens[0] not in ("DIRECTED", "UNDIRECTED"):
        raise ValueError(f"{path}: the first word must be DIRECTED or UNDIRECTED")
    edges = [(tokens[i], tokens[i + 1], float(tokens[i + 2])) for i in range(1, len(tokens), 3)]
    source, *targets = query.split()
    return tokens[0] == "DIRECTED", edges, source, list(dict.fromkeys(targets))

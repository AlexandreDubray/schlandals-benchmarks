"""Writes queries.csv: the queries of the Bayesian networks of instances/.

Each query is the evidence that one leaf of a network (a variable that is no parent) takes one
value, drawn at random: the probability of the evidence, a marginal. A network gets a query per
leaf, at most 200 (on a random subset of its leaves). The output is committed: the queries of a
family never change, so that results stay comparable. The random draws of each network are
seeded by its name, so adding networks leaves the queries of the others as they are.

    python families/bayesian-networks/make_queries.py

Ported from make_schlandals_benchmarks.py of bn-benchmarks.
"""

import hashlib
import os
import random

HERE = os.path.dirname(os.path.abspath(__file__))
SEED = 697458
MAX_QUERIES = 200


def leaves(path):
    """The domain sizes of the variables of a UAI network, and its leaves"""
    content = open(path).read().split()
    number = int(content[1])
    domains = [int(content[2 + i]) for i in range(number)]
    index = 2 + number + 1
    is_leaf = [True] * number
    for _ in range(number):
        size = int(content[index])
        scope = [int(content[index + 1 + i]) for i in range(size)]
        index += size + 1
        for parent in scope[:-1]:
            is_leaf[parent] = False
    return domains, [v for v in range(number) if is_leaf[v]]


def main():
    lines = ["id,file,query,sha256"]
    for name in sorted(os.listdir(os.path.join(HERE, "instances"))):
        path = os.path.join(HERE, "instances", name)
        digest = hashlib.sha256(open(path, "rb").read()).hexdigest()
        domains, leaf = leaves(path)
        rng = random.Random(f"{SEED}/{name}")
        if len(leaf) > MAX_QUERIES:
            rng.shuffle(leaf)
            leaf = sorted(leaf[:MAX_QUERIES])
        stem = name[: -len(".uai")]
        for i, variable in enumerate(leaf):
            value = rng.randrange(domains[variable])
            lines.append(f"bn/{stem}/{i:03d},instances/{name},1 {variable} {value},{digest}")
    with open(os.path.join(HERE, "queries.csv"), "w") as f:
        f.write("\n".join(lines) + "\n")
    print(f"{len(lines) - 1} queries")


if __name__ == "__main__":
    main()

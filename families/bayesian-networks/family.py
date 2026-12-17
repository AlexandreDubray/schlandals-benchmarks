"""The Bayesian networks: how a query becomes the input of each solver.

Every solver gets the network pruned to the evidence: the evidence variables and their
ancestors. The other variables are barren (no evidence below them): summing them out leaves the
probability of the evidence unchanged, since each of their tables sums to 1 for every assignment
of its parents (Shachter, "Evaluating influence diagrams", Operations Research, 1986). Schlandals
gets this for free (its propagation leaves out what cannot reach the evidence), so pruning before
every solver keeps the comparison fair.

The formats (see `bench.families`):

- `native`: the pruned network in the UAI format, and the evidence renumbered, as
  `schlandals.read` takes them;
- `mcc-wmc-enc4`: the pruned network encoded by bn2cnf (`tools/bn2cnf_linux`, from CRIL) in the
  ENC4 encoding (Chavira and Darwiche, "Encoding CNFs to empower component analysis", SAT 2006:
  the tables simplified by prime implicants), with the evidence as unit clauses on the
  indicators of its values, in the format of the Model Counting Competition (weighted model
  counting).
"""

import os
import re
import subprocess
import tempfile

BN2CNF = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tools", "bn2cnf_linux")

VERSION = 1


def read_uai(path):
    """(domains, scopes, tables) of a UAI network, the variable of each table last in its scope"""
    content = open(path).read().split()
    if content[0] != "BAYES":
        raise ValueError(f"{path}: not a Bayesian network")
    number = int(content[1])
    domains = [int(content[2 + i]) for i in range(number)]
    tables = int(content[2 + number])
    index = 3 + number
    scopes = []
    for _ in range(tables):
        size = int(content[index])
        scopes.append([int(content[index + 1 + i]) for i in range(size)])
        index += size + 1
    entries = []
    for _ in range(tables):
        size = int(content[index])
        entries.append(content[index + 1 : index + 1 + size])
        index += size + 1
    return domains, scopes, entries


def parse_evidence(query):
    """[(variable, value)] of an evidence "n v1 x1 ... vn xn" """
    tokens = [int(t) for t in query.split()]
    return [(tokens[1 + 2 * i], tokens[2 + 2 * i]) for i in range(tokens[0])]


def prune(path, query):
    """The UAI text of the network of `path` restricted to the evidence variables of `query` and
    their ancestors, and the evidence renumbered. The kept variables keep their order."""
    domains, scopes, entries = read_uai(path)
    evidence = parse_evidence(query)
    parents = {scope[-1]: scope[:-1] for scope in scopes}
    needed = set()
    stack = [variable for variable, _ in evidence]
    while stack:
        variable = stack.pop()
        if variable not in needed:
            needed.add(variable)
            stack.extend(parents[variable])
    kept = sorted(needed)
    new = {v: i for i, v in enumerate(kept)}
    lines = ["BAYES", str(len(kept)), " ".join(str(domains[v]) for v in kept), str(len(kept))]
    tables = [t for t, scope in enumerate(scopes) if scope[-1] in needed]
    tables.sort(key=lambda t: new[scopes[t][-1]])
    for t in tables:
        lines.append(" ".join([str(len(scopes[t]))] + [str(new[v]) for v in scopes[t]]))
    lines.append("")
    for t in tables:
        lines.append(str(len(entries[t])))
        lines.append(" ".join(entries[t]))
    renumbered = [str(len(evidence))] + [f"{new[v]} {x}" for v, x in evidence]
    return "\n".join(lines) + "\n", " ".join(renumbered)


def native(path, query, out):
    """The pruned network, written to `out`.uai, and its evidence"""
    text, evidence = prune(path, query)
    target = out + ".uai"
    with open(target, "w") as f:
        f.write(text)
    return target, evidence


def mcc_wmc_enc4(path, query, out):
    """The pruned network in ENC4 (bn2cnf -s prime), with the evidence, written to `out`.cnf in the
    format of the Model Counting Competition (weighted model counting)"""
    text, evidence = prune(path, query)
    with tempfile.TemporaryDirectory() as directory:
        uai = os.path.join(directory, "net.uai")
        with open(uai, "w") as f:
            f.write(text)
        cnf, weights, mapping = (os.path.join(directory, n) for n in ("net.cnf", "net.w", "net.map"))
        subprocess.run([BN2CNF, "-i", uai, "-o", cnf, "-w", weights, "-v", mapping, "-s", "prime"],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if not os.path.exists(cnf):
            raise RuntimeError("bn2cnf wrote no encoding")
        with open(cnf) as f:
            header, *clauses = [line for line in f.read().splitlines() if line.strip()]
        lines = []
        for line in open(weights):
            literal, weight = line.split()
            if literal == "0":
                # The constant factor of the encoding: 1 for ENC4
                if float(weight) != 1.0:
                    raise RuntimeError(f"bn2cnf gave a constant factor {weight}")
                continue
            lines.append(f"c p weight {literal} {weight} 0")
        # The literals that stand for each value of each variable: "v = [[l ...][l ...]...]"
        values = {}
        for line in open(mapping):
            variable, rest = line.split("=", 1)
            values[int(variable)] = [[int(x) for x in re.findall(r"-?\d+", part)] for part in rest.split("][")]
    _, variables, clauses_count = header.split()[1:]
    units = [f"{literal} 0" for v, x in parse_evidence(evidence) for literal in values[v][x]]
    target = out + ".cnf"
    with open(target, "w") as f:
        f.write(f"p cnf {variables} {int(clauses_count) + len(units)}\nc t wmc\n")
        f.write("\n".join(lines + clauses + units) + "\n")
    return target, evidence


# `mcc` is the input of the solvers of the Model Counting Competition (d4, Ganak)
FORMATS = {"native": native, "mcc-wmc-enc4": mcc_wmc_enc4, "mcc": mcc_wmc_enc4}

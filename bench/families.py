"""The families of benchmarks and their queries.

A family is a folder of `families/`, with

- `instances/`, its instance files;
- `queries.csv`, its queries: `id,file,query,sha256`, the file relative to the family's folder
  and the hash of its content, so that a result names an instance that did not change;
- `family.py`, which turns a query into the input of a solver: `FORMATS` maps the name of an input
  format to a function `(instance path, query, output path without extension) -> (input file,
  query string)`, and `VERSION` is bumped when a conversion changes, so that the cache of the
  inputs is rebuilt;
- `make_queries.py`, which wrote `queries.csv` (seeded; the queries are committed and never
  regenerated).
"""

import csv
import dataclasses
import hashlib
import importlib.util
import os

from . import ROOT

FAMILIES = os.path.join(ROOT, "families")


@dataclasses.dataclass(frozen=True)
class Query:
    """A query of a family: `id` names it in every result"""

    id: str
    family: str
    file: str
    query: str
    sha256: str
    kind: str  # the kind of the query, one of the `QUERY_KINDS` of its family

    @property
    def path(self):
        return os.path.join(FAMILIES, self.family, self.file)


def names():
    """The families, by name"""
    return sorted(
        d for d in os.listdir(FAMILIES) if os.path.isfile(os.path.join(FAMILIES, d, "queries.csv"))
    )


def queries(families=None):
    """The queries of the given families (all of them by default), in the order of the files"""
    result = []
    for family in families or names():
        kind = module(family).kind
        with open(os.path.join(FAMILIES, family, "queries.csv"), newline="") as f:
            for row in csv.DictReader(f):
                result.append(Query(row["id"], family, row["file"], row["query"], row["sha256"], kind(row["query"])))
    return result


def kinds(family_names=None):
    """The kinds of queries of the families (all of them by default), by name, with their
    descriptions"""
    result = {}
    for family in family_names or names():
        result.update(module(family).QUERY_KINDS)
    return result


def manifest_hash(qs):
    """A hash of a list of queries, to tell whether two runs ran the same ones"""
    h = hashlib.sha256()
    for q in qs:
        h.update(f"{q.id},{q.query},{q.sha256}\n".encode())
    return h.hexdigest()[:16]


_modules = {}


def module(family):
    """The `family.py` of a family"""
    if family not in _modules:
        path = os.path.join(FAMILIES, family, "family.py")
        spec = importlib.util.spec_from_file_location(f"bench_family_{family.replace('-', '_')}", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _modules[family] = mod
    return _modules[family]


def prepare(query, fmt, cache):
    """The input of `query` in the format `fmt`: (input file, query string). Inputs are cached in
    `cache`, by the hash of the instance, the query, the format and the version of the family."""
    mod = module(query.family)
    if fmt not in mod.FORMATS:
        raise ValueError(f"family {query.family} has no format {fmt!r} (it has {sorted(mod.FORMATS)})")
    key = hashlib.sha256(f"{query.sha256}|{query.query}|{fmt}|{mod.VERSION}".encode()).hexdigest()[:20]
    directory = os.path.join(cache, "inputs", query.family, fmt)
    os.makedirs(directory, exist_ok=True)
    out = os.path.join(directory, key)
    done = out + ".done"
    if os.path.exists(done):
        with open(done) as f:
            path, text = f.read().split("\n", 1)
        return path, text
    path, text = mod.FORMATS[fmt](query.path, query.query, out)
    with open(done, "w") as f:
        f.write(f"{path}\n{text}")
    return path, text

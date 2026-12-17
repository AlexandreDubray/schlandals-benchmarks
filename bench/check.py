"""Checking that the solvers agree: the values of the queries solved by several runs (of any
solver, commit or machine) must be equal up to a relative tolerance."""

import collections


def disagreements(runs, tolerance=1e-6):
    """[(query id, {run name: value})] of the queries whose values differ by more than
    `tolerance`, relative to the larger one"""
    values = collections.defaultdict(dict)
    for run in runs:
        name = f"{run.meta['solver']}@{run.label}/{run.meta['machine']}"
        for r in run.results.values():
            if r["status"] == "solved" and r.get("value") is not None:
                values[r["id"]][name] = r["value"]
    found = []
    for query, by_run in sorted(values.items()):
        low, high = min(by_run.values()), max(by_run.values())
        if high - low > tolerance * max(abs(low), abs(high)):
            found.append((query, by_run))
    return found

"""The static site of the results: PAR-2 scores per machine and solver, and cactus plots (of the
last commit of each solver, or of the commits of one). `bench report` writes `site/` (index.html, data.json and plotly.js),
which the Pages workflow publishes."""

import json
import os
import shutil

from . import ROOT, families, results


def data(runs):
    """What the page shows, per machine: the runs with their scores per family and in total"""
    names = families.names()
    machines = {}
    for run in runs:
        meta = run.meta
        entry = {
            "solver": meta["solver"],
            "label": run.label,
            "commit": meta["commit"],
            "commit_date": meta["commit_date"],
            "started": meta.get("started"),
            "partial": meta.get("partial", False),
            "complete": meta.get("complete", False),
            "timeout": meta["timeout"],
            "memory_mb": meta.get("memory_mb"),
            # Runs from before the memory budget: their memory was the limit of the address space
            "address_space_mb": meta.get("address_space_mb", meta.get("memory_mb")),
            "budgeted": "address_space_mb" in meta,
            "jobs": meta.get("jobs"),
            "scores": {},
        }
        # The total only for a run of every family: a solver that runs some of them is compared
        # on those only
        covers_all = set(meta.get("families", names)) >= set(names)
        for family in ([None] if covers_all else []) + names:
            solved, total = run.solved(family)
            if total == 0:
                continue
            entry["scores"][family or "all"] = {
                "solved": solved,
                "total": total,
                "par2": round(run.par2(family), 3),
                "cactus": [round(t, 4) for t in run.cactus(family)],
            }
        machines.setdefault(meta["machine"], []).append(entry)
    for entries in machines.values():
        entries.sort(key=lambda e: (e["solver"], e["commit_date"], e["started"] or ""))
    latest = max(
        ((e["started"] or "", m) for m, entries in machines.items() for e in entries), default=("", None)
    )[1]
    return {"families": names, "machines": machines, "default_machine": latest}


def write(out=None, results_dir=None):
    """Writes the site to `out` (site/ by default) and returns its index"""
    out = out or os.path.join(ROOT, "site")
    os.makedirs(out, exist_ok=True)
    import plotly  # the plotting library is copied into the site, which needs nothing else

    shutil.copy(os.path.join(os.path.dirname(plotly.__file__), "package_data", "plotly.min.js"), out)
    payload = json.dumps(data(results.load(results_dir)))
    with open(os.path.join(out, "data.json"), "w") as f:
        f.write(payload)
    with open(os.path.join(os.path.dirname(__file__), "report.html")) as f:
        page = f.read().replace("/*DATA*/null", payload)
    index = os.path.join(out, "index.html")
    with open(index, "w") as f:
        f.write(page)
    return index

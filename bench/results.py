"""Reading the results: runs, PAR-2 scores and cactus curves."""

import dataclasses
import json
import os

from . import ROOT


@dataclasses.dataclass
class Run:
    """One run: a solver at a commit on a machine, and its result per query id"""

    meta: dict
    results: dict

    @property
    def label(self):
        return self.meta["commit"][:12] + ("-dirty" if self.meta.get("dirty") else "")

    def par2(self, family=None):
        """The PAR-2 score of the run: the mean time of its queries (of `family`, or all), a
        query not solved counting twice the time limit (as in the SAT competitions)"""
        lines = [r for r in self.results.values() if family is None or r.get("family") == family]
        if not lines:
            return None
        penalty = 2 * self.meta["timeout"]
        return sum(r["time"] if r["status"] == "solved" else penalty for r in lines) / len(lines)

    def solved(self, family=None):
        """The number of queries solved, and the number run"""
        lines = [r for r in self.results.values() if family is None or r.get("family") == family]
        return sum(r["status"] == "solved" for r in lines), len(lines)

    def cactus(self, family=None):
        """The times of the solved queries, sorted: the k-th is the time within which k + 1 are
        solved"""
        return sorted(
            r["time"] for r in self.results.values()
            if r["status"] == "solved" and (family is None or r.get("family") == family)
        )


def load(results=None):
    """Every run of the results folder: results/<machine>/<solver>/<commit>.json(l)"""
    results = results or os.path.join(ROOT, "results")
    runs = []
    if not os.path.isdir(results):
        return runs
    for machine in sorted(os.listdir(results)):
        if not os.path.isdir(os.path.join(results, machine)):
            continue
        for solver in sorted(os.listdir(os.path.join(results, machine))):
            if solver == "toolchains":  # the locks of the toolchains (bench.toolchain)
                continue
            directory = os.path.join(results, machine, solver)
            if not os.path.isdir(directory):
                continue
            for name in sorted(os.listdir(directory)):
                if not name.endswith(".json"):
                    continue
                with open(os.path.join(directory, name)) as f:
                    meta = json.load(f)
                lines = {}
                path = os.path.join(directory, name[: -len(".json")] + ".jsonl")
                if os.path.exists(path):
                    with open(path) as f:
                        for line in f:
                            if line.strip():
                                r = json.loads(line)
                                lines[r["id"]] = r
                runs.append(Run(meta, lines))
    return runs

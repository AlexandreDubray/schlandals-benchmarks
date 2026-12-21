"""The solvers, from `solvers.toml`, and their builds.

Every solver is described the same way, Schlandals included:

    [[solver]]
    name   = "schlandals"          # the name of its results (results/<machine>/<name>/)
    repo   = "https://..."         # a git repository, or `path` for a local checkout
    commit = "main"                # with `repo`: a hash, a tag or a branch (its current head)
    build  = "..."                 # shell commands run in the checkout, once per commit
    run    = "..."                 # the command of one query: {input}, {query}, {driver},
                                   # and {memory} for where the arguments of `memory` go (the end
                                   # by default)
    memory = "--max-mb {mb}"       # optional, the arguments that give it the memory budget of a
                                   # run ({mb} megabytes), when there is one
    driver = "drivers/x.py"        # optional, a script of this repository ({driver})
    input  = "native"              # the input format, from the family (see bench.families)
    parse  = "json"                # how to read the value: "json" or "regex:<pattern>"
    toolchain = true               # build with the toolchain (bench.toolchain; the default)
    families = ["..."]             # optional, the only families it runs (all by default)
    queries = ["..."]              # optional, the only kinds of queries it supports (all by
                                   # default; see the QUERY_KINDS of the families)

Two solvers with the same repository, commit and build (two configurations of Schlandals) share
one build. With `path`, the checkout is built in place, at whatever it holds: its HEAD commit,
marked dirty if it has changes.
"""

import dataclasses
import fractions
import hashlib
import json
import os
import re
import shlex
import subprocess

try:
    import tomllib
except ImportError:  # Python 3.10
    import tomli as tomllib

from . import ROOT, toolchain as toolchains


@dataclasses.dataclass
class Solver:
    name: str
    run: str
    input: str
    parse: str
    build: str = ""
    repo: str = ""
    path: str = ""
    commit: str = ""
    driver: str = ""
    memory: str = ""
    toolchain: bool = True
    families: list = dataclasses.field(default_factory=list)
    queries: list = dataclasses.field(default_factory=list)

    def __post_init__(self):
        if bool(self.repo) == bool(self.path):
            raise ValueError(f"solver {self.name}: give exactly one of repo and path")
        if self.repo and not self.commit:
            raise ValueError(f"solver {self.name}: a solver from a repository needs a commit")
        if not (self.parse == "json" or self.parse.startswith("regex:")):
            raise ValueError(f"solver {self.name}: parse must be \"json\" or \"regex:<pattern>\"")


def load(paths=None):
    """The solvers of `solvers.toml`, and of `solvers.local.toml` if there is one (not committed:
    for local checkouts during development), by name"""
    if paths is None:
        paths = [os.path.join(ROOT, "solvers.toml"), os.path.join(ROOT, "solvers.local.toml")]
    entries = []
    for path in paths:
        if os.path.exists(path):
            with open(path, "rb") as f:
                entries.extend(tomllib.load(f).get("solver", []))
    solvers = {}
    for entry in entries:
        solver = Solver(**entry)
        if solver.name in solvers:
            raise ValueError(f"solver {solver.name} is defined twice")
        solvers[solver.name] = solver
    return solvers


@dataclasses.dataclass
class Build:
    """A built solver: where it runs, and the commit it was built from"""

    directory: str
    commit: str
    date: str
    dirty: bool
    toolchain: str = ""  # the hash of the lock of the toolchain it was built with, if any

    @property
    def label(self):
        return self.commit[:12] + ("-dirty" if self.dirty else "")


def _git(directory, *args):
    return subprocess.run(["git", "-C", directory, *args], check=True, capture_output=True, text=True).stdout.strip()


def build(solver, cache, log=print):
    """Checks out and builds `solver` (once per commit), and returns its build"""
    env, toolchain_hash, spec = None, "", ""
    if solver.build and solver.toolchain:
        target = toolchains.ensure(cache, log=log)
        env = toolchains.build_environment(target)
        toolchain_hash = toolchains.lock(target)[0]
        spec = toolchains.spec_hash()
    if solver.path:
        directory = os.path.abspath(os.path.expanduser(solver.path))
        dirty = bool(_git(directory, "status", "--porcelain", "--untracked-files=no"))
        if solver.build:
            log(f"building {solver.name} in {directory}")
            subprocess.run(solver.build, shell=True, cwd=directory, check=True, executable="/bin/bash", env=env)
    else:
        # A clone of the repository, fetched at each run, resolves the commit (a hash, a tag or a
        # branch, then its current head); each commit is built once, in its own checkout
        mirror = os.path.join(cache, "repos", hashlib.sha256(solver.repo.encode()).hexdigest()[:12])
        if not os.path.isdir(os.path.join(mirror, ".git")):
            log(f"cloning {solver.repo}")
            subprocess.run(["git", "clone", "--quiet", solver.repo, mirror], check=True)
        else:
            _git(mirror, "fetch", "--quiet", "--tags", "origin")
        commit = None
        for ref in (f"origin/{solver.commit}", solver.commit):
            try:
                commit = _git(mirror, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}")
                break
            except subprocess.CalledProcessError:
                continue
        if commit is None:
            raise SystemExit(f"solver {solver.name}: no commit {solver.commit!r} in {solver.repo}")
        # A build is made again with another build command or another toolchain
        key = hashlib.sha256(f"{solver.repo}|{solver.build}|{spec}".encode()).hexdigest()[:12]
        directory = os.path.join(cache, "builds", key, commit)
        marker = os.path.join(directory, ".bench-built")
        if not os.path.exists(marker):
            if not os.path.isdir(os.path.join(directory, ".git")):
                subprocess.run(["git", "clone", "--quiet", mirror, directory], check=True)
            _git(directory, "checkout", "--quiet", commit)
            log(f"building {solver.name} at {commit[:12]}")
            if solver.build:
                subprocess.run(solver.build, shell=True, cwd=directory, check=True, executable="/bin/bash", env=env)
            open(marker, "w").close()
        dirty = False
    commit = _git(directory, "rev-parse", "HEAD")
    date = _git(directory, "log", "-1", "--format=%cI", "HEAD")
    return Build(directory, commit, date, dirty, toolchain_hash)


def command(solver, input_path, query, memory_mb=None):
    """The command of one query, as a list of arguments: with a memory budget (megabytes), the
    arguments of `memory` that give it to the solver are added"""
    driver = os.path.join(ROOT, solver.driver) if solver.driver else ""
    memory = solver.memory.format(mb=int(memory_mb)) if memory_mb and solver.memory else ""
    template = solver.run if "{memory}" in solver.run else solver.run + " {memory}"
    text = template.format(input=shlex.quote(input_path), query=shlex.quote(query), driver=shlex.quote(driver),
                           memory=memory)
    return shlex.split(text)


def parse(solver, stdout):
    """The value and the other fields a solver printed: (value or None, extra fields)"""
    if solver.parse == "json":
        for line in reversed(stdout.strip().splitlines()):
            line = line.strip()
            if line.startswith("{"):
                fields = json.loads(line)
                return fields.pop("value", None), fields
        return None, {}
    pattern = re.compile(solver.parse[len("regex:"):], re.MULTILINE)
    match = pattern.search(stdout)
    if not match:
        return None, {}
    # A value may be a fraction, as exact rational counts are printed ("109/2000")
    return float(fractions.Fraction(match.group(1))), {}

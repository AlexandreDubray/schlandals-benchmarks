import dataclasses
import json
import os
import subprocess
import sys

import pytest

from bench import ROOT, check, families, report, results, run, solvers, toolchain


def some(family, step):
    qs = families.queries([family])
    return qs[::step]


# -- families ----------------------------------------------------------------------------------


def test_the_manifests_name_their_instances_by_hash():
    import hashlib

    qs = families.queries()
    assert len({q.id for q in qs}) == len(qs)
    for path in {q.path for q in qs[::50]}:
        expected = {q.sha256 for q in qs if q.path == path}
        assert expected == {hashlib.sha256(open(path, "rb").read()).hexdigest()}


def test_pruning_keeps_the_probability(tmp_path):
    schlandals = pytest.importorskip("schlandals")
    checked = 0
    for q in some("gridkit", 23) + some("topology-zoo", 61):
        full, weights = schlandals.read(q.path, q.query)
        config = schlandals.SearchConfig(time_limit=2)
        expected = schlandals.solve(full, weights, config=config)
        if expected.epsilon > 1e-9:
            continue
        path, text = families.prepare(q, "native", str(tmp_path))
        pruned, pruned_weights = schlandals.read(path, text)
        got = schlandals.solve(pruned, pruned_weights).estimate
        assert got == pytest.approx(expected.estimate, rel=1e-9, abs=1e-12), q.id
        assert pruned.number_variables <= full.number_variables
        checked += 1
    assert checked > 20


def test_the_two_families_have_queries_of_one_five_and_ten_targets():
    for family in ["gridkit", "topology-zoo"]:
        targets = {len(q.query.split()) - 1 for q in families.queries([family])}
        assert targets == {1, 5, 10}
        assert all(q.id.startswith(family + "/") for q in families.queries([family]))


def test_pruning_keeps_the_edges_towards_any_target(tmp_path):
    # s -> a -> t1, s -> b -> t2, c -> t1 (c unreachable), t1 -> d (reaching no target)
    path = tmp_path / "g.graph"
    path.write_text("DIRECTED\ns a 0.5\na t1 0.5\ns b 0.5\nb t2 0.5\nc t1 0.5\nt1 d 0.5\n")
    mod = families.module("gridkit")
    _, kept = mod.prune(str(path), "s t1 t2")
    assert [(u, v) for u, v, _ in kept] == [("s", "a"), ("a", "t1"), ("s", "b"), ("b", "t2")]
    _, kept = mod.prune(str(path), "s t1")
    assert [(u, v) for u, v, _ in kept] == [("s", "a"), ("a", "t1")]


def test_a_graph_without_a_path_is_kept_whole():
    mod = families.module("gridkit")
    path = os.path.join(families.FAMILIES, "gridkit", "instances", "europe", "Albania.graph")
    directed, edges = mod.read_graph(path)
    _, kept = mod.prune(path, f"{edges[0][0]} no-such-node")
    assert kept == edges
    # One target out of reach is enough
    _, kept = mod.prune(path, f"{edges[0][0]} {edges[0][1]} no-such-node")
    assert kept == edges


def test_inputs_are_cached(tmp_path):
    q = families.queries(["gridkit"])[0]
    first = families.prepare(q, "native", str(tmp_path))
    mtime = os.path.getmtime(first[0])
    assert families.prepare(q, "native", str(tmp_path)) == first
    assert os.path.getmtime(first[0]) == mtime
    with pytest.raises(ValueError, match="no format"):
        families.prepare(q, "nothing", str(tmp_path))


# -- solvers and runs --------------------------------------------------------------------------


def fake(tmp_path, name, script, parse="json"):
    """A solver that runs a Python script, from a local git repository"""
    import subprocess

    repo = tmp_path / name
    repo.mkdir()
    (repo / "solve.py").write_text(script)
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", "add", "."], check=True)
    subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x"], check=True)
    return solvers.Solver(name=name, path=str(repo), run=f"{sys.executable} solve.py {{input}} {{query}}", input="native", parse=parse)


def test_parsing_json_and_regex_outputs():
    s = solvers.Solver(name="a", path=".", run="x", input="native", parse="json")
    assert solvers.parse(s, 'log\n{"value": 0.5, "nodes": 3}\n') == (0.5, {"nodes": 3})
    assert solvers.parse(s, "nothing") == (None, {})
    r = solvers.Solver(name="b", path=".", run="x", input="native", parse=r"regex:^s wmc (\S+)$")
    assert solvers.parse(r, "c comment\ns wmc 1.5e-3\n") == (0.0015, {})


def test_a_solver_needs_a_repository_or_a_path():
    with pytest.raises(ValueError, match="exactly one"):
        solvers.Solver(name="a", run="x", input="native", parse="json")
    with pytest.raises(ValueError, match="commit"):
        solvers.Solver(name="a", repo="r", run="x", input="native", parse="json")


def test_a_run_records_each_status(tmp_path):
    cases = {
        "ok": 'print(\'{"value": 0.25}\')',
        "slow": "import time; time.sleep(30)",
        "crash": "raise SystemExit('boom')",
        "memory": "x = bytearray(2 * 1024 ** 3)",
        "silent": "print('nothing')",
    }
    for name, script in cases.items():
        s = fake(tmp_path, name, "import sys\n" + script + "\n")
        b = solvers.build(s, str(tmp_path / "cache"))
        q = families.queries(["gridkit"])[0]
        r = run.query_result(s, b, q, str(tmp_path / "cache"), timeout=1, memory_mb=1024)
        expected = {"ok": "solved", "slow": "timeout", "crash": "error", "memory": "memout", "silent": "error"}[name]
        assert r["status"] == expected, (name, r)
        if name == "ok":
            assert r["value"] == 0.25 and r["family"] == "gridkit"
        if name == "slow":
            assert 1 <= r["time"] < 5


def test_a_run_writes_its_results_and_resumes(tmp_path, monkeypatch):
    s = fake(tmp_path, "ok", 'import sys\nprint(\'{"value": 0.5}\')\n')
    monkeypatch.setattr(solvers, "load", lambda paths=None: {"ok": s})
    out = tmp_path / "results"
    kwargs = dict(limit=2, timeout=10, machine="m", cache=str(tmp_path / "cache"), results=str(out), log=lambda *_: None)
    [path] = run.run(["ok"], ["gridkit"], **kwargs)
    lines = [json.loads(line) for line in open(path)]
    assert [r["status"] for r in lines] == ["solved", "solved"]
    meta = json.load(open(path[: -len("l")]))
    assert meta["partial"] and meta["complete"] and meta["machine"] == "m" and meta["queries"] == 2
    run.run(["ok"], ["gridkit"], **kwargs)
    assert len(open(path).readlines()) == 2  # nothing run again
    with pytest.raises(SystemExit, match="timeout"):
        run.run(["ok"], ["gridkit"], **{**kwargs, "timeout": 20})


def test_the_address_space_is_a_margin_over_the_memory_budget():
    assert run.address_space_mb(None) is None
    assert run.address_space_mb(6000) == 7200
    assert run.address_space_mb(1001) == 1202  # rounded up


def test_the_memory_budget_is_given_to_the_solvers_that_take_one():
    s = solvers.Solver(name="a", path=".", run="x {input}", memory="--cache {mb}", input="native", parse="json")
    assert solvers.command(s, "f", "q") == ["x", "f"]
    assert solvers.command(s, "f", "q", 6000) == ["x", "f", "--cache", "6000"]
    # Where the run puts them, for the solvers that read their options before the input
    s = dataclasses.replace(s, run="x {memory} {input}")
    assert solvers.command(s, "f", "q") == ["x", "f"]
    assert solvers.command(s, "f", "q", 6000) == ["x", "--cache", "6000", "f"]
    t = solvers.Solver(name="b", path=".", run="x {input}", input="native", parse="json")
    assert solvers.command(t, "f", "q", 6000) == ["x", "f"]


def test_a_query_gets_its_budget_and_a_larger_address_space(tmp_path):
    script = (
        "import json, resource, sys\n"
        "budget = int(sys.argv[sys.argv.index('--budget') + 1])\n"
        "print(json.dumps({'value': 0.5, 'budget': budget, 'space': resource.getrlimit(resource.RLIMIT_AS)[0]}))\n"
    )
    s = dataclasses.replace(fake(tmp_path, "budget", script), memory="--budget {mb}")
    b = solvers.build(s, str(tmp_path / "cache"))
    q = families.queries(["gridkit"])[0]
    r = run.query_result(s, b, q, str(tmp_path / "cache"), timeout=10, memory_mb=1000)
    assert r["status"] == "solved", r
    assert r["budget"] == 1000 and r["space"] == 1200 * 1024 * 1024


def test_a_run_is_not_resumed_with_another_memory_budget(tmp_path, monkeypatch):
    s = fake(tmp_path, "ok", 'import sys\nprint(\'{"value": 0.5}\')\n')
    monkeypatch.setattr(solvers, "load", lambda paths=None: {"ok": s})
    out = tmp_path / "results"
    kwargs = dict(limit=1, timeout=10, memory_mb=1000, machine="m", cache=str(tmp_path / "cache"), results=str(out),
                  log=lambda *_: None)
    [path] = run.run(["ok"], ["gridkit"], **kwargs)
    meta = json.load(open(path[: -len("l")]))
    assert meta["memory_mb"] == 1000 and meta["address_space_mb"] == 1200
    with pytest.raises(SystemExit, match="memory_mb"):
        run.run(["ok"], ["gridkit"], **{**kwargs, "memory_mb": 2000})


def test_the_output_of_d4_and_ganak_is_read():
    configured = solvers.load([os.path.join(ROOT, "solvers.toml")])
    d4 = "c [D4] Competition version\ns SATISFIABLE\nc s type mc\nc s exact quadruple int 0.0545\n"
    assert solvers.parse(configured["d4"], d4) == (0.0545, {})
    zero = "s UNSATISFIABLE\nc s type mc\nc s log10-estimate -inf\nc s exact quadruple int 0\n"
    assert solvers.parse(configured["d4"], zero) == (0.0, {})
    ganak = "s SATISFIABLE\nc s type wmc\nc s exact arb float 2.5e-01\n"
    assert solvers.parse(configured["ganak"], ganak) == (0.25, {})


def test_the_schlandals_driver_takes_a_memory_limit(tmp_path):
    pytest.importorskip("schlandals")
    q = families.queries(["gridkit"])[0]
    path, text = families.prepare(q, "native", str(tmp_path / "cache"))
    driver = os.path.join(ROOT, "drivers", "run_schlandals.py")
    values = []
    for branching in ["in", "beam"]:
        done = subprocess.run([sys.executable, driver, path, text, "--memory-limit", "100", "--branching", branching],
                              capture_output=True, text=True, check=True)
        values.append(json.loads(done.stdout)["value"])
    assert 0 <= values[0] <= 1 and values[1] == pytest.approx(values[0], abs=1e-9)


def test_a_solver_restricted_to_families_runs_only_them(tmp_path, monkeypatch):
    s = dataclasses.replace(fake(tmp_path, "ok", 'import sys\nprint(\'{"value": 0.5}\')\n'),
                            families=["topology-zoo"])
    monkeypatch.setattr(solvers, "load", lambda paths=None: {"ok": s})
    kwargs = dict(limit=2, timeout=10, machine="m", cache=str(tmp_path / "cache"), results=str(tmp_path / "results"),
                  log=lambda *_: None)
    [path] = run.run(["ok"], None, **kwargs)
    lines = [json.loads(line) for line in open(path)]
    assert [r["family"] for r in lines] == ["topology-zoo"] * 2
    meta = json.load(open(path[: -len("l")]))
    assert meta["families"] == ["topology-zoo"] and meta["queries"] == 2
    # Asked for other families only, it is skipped
    assert run.run(["ok"], ["gridkit"], **kwargs) == []
    # An unknown family is refused
    monkeypatch.setattr(solvers, "load", lambda paths=None: {"ok": dataclasses.replace(s, families=["nope"])})
    with pytest.raises(SystemExit, match="nope"):
        run.run(["ok"], None, **kwargs)


def test_a_run_of_some_families_has_no_total():
    graphs = make_run("a", "1", "2026-01-01", [1, 2])
    for line in graphs.results.values():
        line["family"] = "topology-zoo"
    graphs.meta["families"] = ["topology-zoo"]
    every = make_run("b", "1", "2026-01-01", [1, 2])
    entries = {e["solver"]: e for e in report.data([graphs, every])["machines"]["m"]}
    assert set(entries["a"]["scores"]["*"]) == {"topology-zoo"}
    assert "all" in entries["b"]["scores"]["*"]


def test_a_solver_of_some_kinds_of_queries_runs_only_them(tmp_path, monkeypatch):
    s = dataclasses.replace(fake(tmp_path, "ok", 'import sys\nprint(\'{"value": 0.5}\')\n'), queries=["k-terminal"])
    monkeypatch.setattr(solvers, "load", lambda paths=None: {"ok": s})
    kwargs = dict(limit=3, timeout=10, machine="m", cache=str(tmp_path / "cache"), results=str(tmp_path / "results"),
                  log=lambda *_: None)
    [path] = run.run(["ok"], ["gridkit"], **kwargs)
    lines = [json.loads(line) for line in open(path)]
    assert len(lines) == 3 and {r["kind"] for r in lines} == {"k-terminal"}
    meta = json.load(open(path[: -len("l")]))
    assert meta["query_kinds"] == ["k-terminal"]
    # Compared on its kind only: no score over all the kinds
    entry = report.data(results.load(str(tmp_path / "results")))["machines"]["m"][0]
    assert set(entry["scores"]) == {"k-terminal"}
    # An unknown kind is refused
    monkeypatch.setattr(solvers, "load", lambda paths=None: {"ok": dataclasses.replace(s, queries=["nope"])})
    with pytest.raises(SystemExit, match="nope"):
        run.run(["ok"], None, **kwargs)


def test_the_kind_of_a_query_is_its_number_of_targets():
    mod = families.module("gridkit")
    assert set(mod.QUERY_KINDS) == {"two-terminal", "k-terminal"}
    assert (mod.kind("s t"), mod.kind("s t1 t2"), mod.kind("s t1 t2 t3 t4 t5")) == ("two-terminal", "k-terminal", "k-terminal")
    assert families.kinds() == mod.QUERY_KINDS
    assert {q.kind for q in families.queries(["topology-zoo"])} == {"two-terminal", "k-terminal"}


# -- results, check and report -----------------------------------------------------------------


def make_run(solver, commit, date, times, timeout=10, values=None, machine="m"):
    meta = {"solver": solver, "commit": commit * 10, "commit_date": date, "machine": machine, "timeout": timeout,
            "started": date, "partial": False, "complete": True}
    lines = {}
    for i, t in enumerate(times):
        lines[f"q{i}"] = {"id": f"q{i}", "family": "gridkit", "kind": "two-terminal", "time": t or timeout,
                          "status": "solved" if t else "timeout", "value": (values or {}).get(i, 0.5)}
    return results.Run(meta, lines)


def test_par2_counts_twice_the_timeout_for_what_is_not_solved():
    r = make_run("s", "a", "2026-01-01", [1.0, 3.0, None])
    assert r.par2() == pytest.approx((1 + 3 + 20) / 3)
    assert r.solved() == (2, 3)
    assert r.cactus() == [1.0, 3.0]
    assert r.par2("topology-zoo") is None


def test_check_finds_the_values_that_disagree():
    a = make_run("s", "a", "2026-01-01", [1.0, 1.0])
    b = make_run("d4", "b", "2026-01-01", [1.0, 1.0], values={1: 0.5000001})
    assert check.disagreements([a, b], 1e-9)[0][0] == "q1"
    assert check.disagreements([a, b], 1e-6) == []


def test_the_report_shows_the_runs_per_machine(tmp_path, monkeypatch):
    pytest.importorskip("plotly")
    runs = [make_run("s", "a", "2026-01-01", [1.0]), make_run("s", "b", "2026-02-01", [2.0], machine="n")]
    monkeypatch.setattr(results, "load", lambda _=None: runs)
    index = report.write(str(tmp_path / "site"))
    d = report.data(runs)
    assert set(d["machines"]) == {"m", "n"} and d["default_machine"] == "n"
    scores = d["machines"]["m"][0]["scores"]
    assert scores["*"]["all"]["par2"] == 1.0 and scores["two-terminal"]["all"]["par2"] == 1.0
    assert d["kinds"] == families.kinds()
    page = open(index).read()
    assert "/*DATA*/" not in page and '"default_machine": "n"' in page
    # The cactus plot: time on the x axis, the share of the queries solved on the y axis
    assert 'title: { text: "queries solved (%)" }' in page and 'colspan="2" class="group"' in page
    assert "PAR-2 over the commits" not in page
    assert os.path.exists(tmp_path / "site" / "plotly.min.js")


def test_a_solver_from_a_repository_is_built_once_per_commit(tmp_path):
    import subprocess

    s = fake(tmp_path, "repo", 'print(\'{"value": 1.0}\')\n')
    git = ["git", "-C", s.path, "-c", "user.name=t", "-c", "user.email=t@t"]
    branch = subprocess.run(["git", "-C", s.path, "branch", "--show-current"], capture_output=True, text=True).stdout.strip()
    remote = solvers.Solver(name="r", repo=s.path, commit=branch, run=s.run, input="native", parse="json",
                            build="echo built >> built.txt", toolchain=False)
    cache = str(tmp_path / "cache")
    first = solvers.build(remote, cache, log=lambda *_: None)
    assert solvers.build(remote, cache, log=lambda *_: None).directory == first.directory
    assert open(os.path.join(first.directory, "built.txt")).read() == "built\n"
    # A new commit on the branch is fetched and built in its own checkout
    (tmp_path / "repo" / "solve.py").write_text('print(\'{"value": 2.0}\')\n')
    subprocess.run(git + ["commit", "-qam", "y"], check=True)
    second = solvers.build(remote, cache, log=lambda *_: None)
    assert second.commit != first.commit and second.directory != first.directory
    with pytest.raises(SystemExit, match="no commit"):
        solvers.build(solvers.Solver(name="r", repo=s.path, commit="nothing", run=s.run, input="native", parse="json"),
                      cache, log=lambda *_: None)


def test_the_competition_input_of_a_graph(tmp_path):
    q = families.queries(["gridkit"])[0]
    path, text = families.prepare(q, "mcc", str(tmp_path))
    lines = open(path).read().splitlines()
    variables, clauses = map(int, lines[0].split()[2:])
    body = [line for line in lines if not line.startswith(("p", "c"))]
    assert lines[1] == "c t pwmc" and len(body) == clauses
    show = [int(x) for x in lines[2].split()[3:-1]]
    weights = [line for line in lines if line.startswith("c p weight")]
    # Each edge weighted both ways, p and 1 - p
    assert len(weights) == 2 * len(show)
    first = {int(w.split()[3]): float(w.split()[4]) for w in weights}
    assert all(abs(first[e] + first[-e] - 1) < 1e-12 for e in show)
    assert max(abs(int(x)) for line in body for x in line.split()[:-1]) <= variables
    assert text == q.query


def test_the_competition_input_of_several_targets(tmp_path):
    q = next(q for q in families.queries(["topology-zoo"]) if len(q.query.split()) == 6)
    path, _ = families.prepare(q, "mcc", str(tmp_path))
    lines = open(path).read().splitlines()
    body = [line for line in lines if not line.startswith(("p", "c"))]
    # The source is a unit clause, then the clause that not every target is reached
    source, targets = body[-2].split(), body[-1].split()
    assert len(source) == 2 and int(source[0]) > 0
    assert len(targets) == 6 and all(int(x) < 0 for x in targets[:-1]) and targets[-1] == "0"


def test_the_topology_zoo_conversion_keeps_the_largest_component(tmp_path):
    import importlib.util

    spec = importlib.util.spec_from_file_location("convert", os.path.join(families.FAMILIES, "topology-zoo", "convert.py"))
    convert = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(convert)
    # A triangle 0-1-2 with a parallel link 0-1 and a self-loop on 2, and an apart edge 3-4
    edges = [(0, 1), (0, 1), (1, 2), (2, 0), (2, 2), (3, 4)]
    graphml = tmp_path / "net.graphml"
    graphml.write_text(
        '<?xml version="1.0"?><graphml xmlns="http://graphml.graphdrawing.org/xmlns"><graph edgedefault="undirected">'
        + "".join(f'<node id="{n}"/>' for n in range(5))
        + "".join(f'<edge source="{u}" target="{v}"/>' for u, v in edges)
        + "</graph></graphml>"
    )
    assert convert.convert(str(graphml)) == "UNDIRECTED\n0 1 0.875\n0 1 0.875\n1 2 0.875\n2 0 0.875\n"


@pytest.mark.parametrize("driver", ["run_graphillion", "run_problog"])
def test_the_competitor_drivers_compute_the_reliability(tmp_path, driver):
    pytest.importorskip({"run_graphillion": "graphillion", "run_problog": "problog"}[driver])
    import itertools

    # A square a - b - c - d - a with a diagonal a - c and a parallel edge a - b
    edges = [("a", "b", 0.5), ("b", "c", 0.6), ("c", "d", 0.7), ("d", "a", 0.8), ("a", "c", 0.9), ("a", "b", 0.3)]
    path = tmp_path / "g.graph"
    path.write_text("UNDIRECTED\n" + "".join(f"{u} {v} {p}\n" for u, v, p in edges))

    def expected(targets):
        total = 0.0
        for present in itertools.product([True, False], repeat=len(edges)):
            weight, seen = 1.0, {"a"}
            for (_, _, p), up in zip(edges, present):
                weight *= p if up else 1 - p
            for _ in edges:
                seen |= {y for (u, v, _), up in zip(edges, present) if up for x, y in ((u, v), (v, u)) if x in seen}
            total += weight if not set(targets) <= seen else 0.0
        return total

    for targets in [["c"], ["b", "d"], ["b", "c", "d"]]:
        done = subprocess.run([sys.executable, os.path.join(ROOT, "drivers", driver + ".py"), str(path),
                               " ".join(["a", *targets])], capture_output=True, text=True, check=True)
        assert json.loads(done.stdout)["value"] == pytest.approx(expected(targets), abs=1e-12)


def test_fractions_are_read_as_values():
    r = solvers.Solver(name="g", path=".", run="x", input="mcc", parse=r"regex:^c s exact \S+ \S+ (\S+)$")
    assert solvers.parse(r, "c s exact arb frac 109/2000\n") == (0.0545, {})
    assert solvers.parse(r, "c s exact quadruple float 5.45000000e-02\n") == (0.0545, {})


def test_files_next_to_the_machines_are_ignored(tmp_path):
    (tmp_path / ".gitkeep").write_text("")
    assert results.load(str(tmp_path)) == []


# -- the toolchain -----------------------------------------------------------------------------

FAKE_CONDA = """#!/bin/sh
# A stand-in for conda: records its calls, and makes an environment with bin/ and lib/
echo "$@" >> "$(dirname "$0")/calls"
if [ "$1" = "env" ]; then
    mkdir -p "$4/bin" "$4/lib" "$4/include"
elif [ "$1" = "list" ]; then
    echo "@EXPLICIT"; echo "https://conda.anaconda.org/conda-forge/fake-1.0.conda"
fi
"""


@pytest.fixture
def fake_conda(tmp_path, monkeypatch):
    tools = tmp_path / "tools"
    tools.mkdir()
    conda = tools / "conda"
    conda.write_text(FAKE_CONDA)
    conda.chmod(0o755)
    monkeypatch.setenv("CONDA_EXE", str(conda))
    environment = tmp_path / "environment.yml"
    environment.write_text("dependencies: [gmp]\n")
    monkeypatch.setattr(toolchain, "ENVIRONMENT", str(environment))
    return tools / "calls", environment


def test_the_toolchain_is_created_once_and_again_when_its_environment_changes(tmp_path, fake_conda):
    calls, environment = fake_conda
    cache = str(tmp_path / "cache")
    target = toolchain.ensure(cache, str(environment), log=lambda *_: None)
    assert os.path.isdir(os.path.join(target, "bin"))
    assert toolchain.ensure(cache, str(environment), log=lambda *_: None) == target
    assert sum(line.startswith("env create") for line in open(calls)) == 1
    lock_hash, text = toolchain.lock(target)
    assert "fake-1.0" in text and len(lock_hash) == 12
    environment.write_text("dependencies: [gmp, mpfr]\n")
    toolchain.ensure(cache, str(environment), log=lambda *_: None)
    assert sum(line.startswith("env create") for line in open(calls)) == 2


def test_a_build_sees_the_toolchain_only(tmp_path):
    target = str(tmp_path / "tc")
    os.makedirs(os.path.join(target, "bin"))
    open(os.path.join(target, "bin", "g++"), "w").close()
    env = toolchain.build_environment(target, {"PATH": "/usr/bin", "CONDA_PREFIX": "/opt/conda", "VIRTUAL_ENV": "/v",
                                               "CPPFLAGS": "-I/opt/conda/include", "LDFLAGS": "-L/opt/conda/lib",
                                               "LD_LIBRARY_PATH": "/opt/conda/lib", "CC": "/opt/conda/bin/gcc"})
    assert env["PATH"].split(os.pathsep)[0] == os.path.join(target, "bin")
    assert env["CPATH"] == os.path.join(target, "include")
    assert env["LDFLAGS"] == f"-L{os.path.join(target, 'lib')} -Wl,-rpath,{os.path.join(target, 'lib')}"
    assert "CPPFLAGS" not in env and "LD_LIBRARY_PATH" not in env
    assert env["CXX"] == os.path.join(target, "bin", "g++") and "CC" not in env
    assert "CONDA_PREFIX" not in env and "VIRTUAL_ENV" not in env
    assert env["CMAKE_POLICY_VERSION_MINIMUM"] == "3.5"


def test_solvers_are_built_with_the_toolchain_and_again_when_it_changes(tmp_path, fake_conda, monkeypatch):
    calls, environment = fake_conda
    s = fake(tmp_path, "tc", 'print(\'{"value": 1.0}\')\n')
    remote = solvers.Solver(name="r", repo=s.path, commit="HEAD", run=s.run, input="native", parse="json",
                            build='echo "$BENCH_TOOLCHAIN" > toolchain.txt')
    cache = str(tmp_path / "cache")
    first = solvers.build(remote, cache, log=lambda *_: None)
    assert open(os.path.join(first.directory, "toolchain.txt")).read().strip() == toolchain.prefix(cache)
    assert first.toolchain == toolchain.lock(toolchain.prefix(cache))[0]
    environment.write_text("dependencies: [gmp, flint]\n")
    second = solvers.build(remote, cache, log=lambda *_: None)
    assert second.directory != first.directory and second.commit == first.commit


def test_a_toolchain_needs_conda(monkeypatch, tmp_path):
    monkeypatch.delenv("CONDA_EXE", raising=False)
    monkeypatch.delenv("MAMBA_EXE", raising=False)
    monkeypatch.setenv("PATH", str(tmp_path))
    with pytest.raises(SystemExit, match="conda, mamba or micromamba"):
        toolchain.conda_executable()


def test_the_structure_of_queries_is_measured(tmp_path):
    pytest.importorskip("schlandals")
    driver = os.path.join(ROOT, "drivers", "structure.py")
    out = tmp_path / "structure.csv"
    subprocess.run([sys.executable, driver, "--families", "gridkit", "--limit", "3", "--out", str(out)],
                   check=True, capture_output=True)
    import csv

    rows = list(csv.DictReader(open(out)))
    assert len(rows) == 3 and all(r["family"] == "gridkit" for r in rows)
    for r in rows:
        assert int(r["distributions"]) > 0
        # A width of the existential graph: at most its number of vertices
        assert int(r["sweep_width"]) <= int(r["existential_variables"])

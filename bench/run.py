"""Running the queries of the families with solvers, and recording the results.

Each query runs in its own process, in its own process group, with a wall-clock time limit and a
memory budget. The budget is given to the solvers that take one (the `memory` arguments of a
solver: most limit their cache with it), and the address space of the process (RLIMIT_AS) is
limited to `ADDRESS_SPACE_FACTOR` times the budget, for the solvers that take none, or that go
beyond theirs (a budget may cover only the cache). The time of a query is the wall-clock time of that
process, the same measure for every solver; the solver may report its own times too. Results go
to `results/<machine>/<solver>/<commit>.jsonl`, one line per query, written as the queries end, so
that an interrupted run is resumed where it stopped; `<commit>.json` describes the run.
"""

import concurrent.futures
import datetime
import json
import math
import os
import platform
import re
import resource
import signal
import socket
import subprocess
import tempfile
import threading
import time

from . import ROOT, families, solvers, toolchain

STATUSES = ("solved", "timeout", "memout", "error")
ADDRESS_SPACE_FACTOR = 1.2
_MEMORY = re.compile(r"memory|alloc|MemoryError", re.IGNORECASE)


def machine_name():
    """The short host name: the name of a machine in the results"""
    return socket.gethostname().split(".")[0]


def cpu_model():
    try:
        with open("/proc/cpuinfo") as f:
            for line in f:
                if line.startswith("model name"):
                    return line.split(":", 1)[1].strip()
    except OSError:
        pass
    return platform.processor() or platform.machine()


def address_space_mb(memory_mb):
    """The limit of the address space of a query, in megabytes, for a memory budget (None: none)"""
    return math.ceil(ADDRESS_SPACE_FACTOR * memory_mb) if memory_mb else None


def run_one(argv, cwd, timeout, memory_mb):
    """Runs `argv` with the limits, the address space at most `memory_mb` megabytes: (status,
    wall-clock seconds, stdout, stderr, peak RSS in MB)"""

    def limits():
        if memory_mb:
            size = memory_mb * 1024 * 1024
            resource.setrlimit(resource.RLIMIT_AS, (size, size))

    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        start = time.perf_counter()
        try:
            process = subprocess.Popen(argv, cwd=cwd, stdout=out, stderr=err, preexec_fn=limits, start_new_session=True)
        except OSError as e:
            return "error", 0.0, "", str(e), 0.0
        timed_out = False
        while True:
            pid, status, usage = os.wait4(process.pid, os.WNOHANG)
            if pid:
                break
            if time.perf_counter() - start > timeout:
                timed_out = True
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                pid, status, usage = os.wait4(process.pid, 0)
                break
            time.sleep(0.005)
        wall = time.perf_counter() - start
        process.returncode = os.waitstatus_to_exitcode(status)
        out.seek(0)
        err.seek(0)
        stdout = out.read().decode(errors="replace")
        stderr = err.read().decode(errors="replace")
    rss = usage.ru_maxrss / 1024  # kilobytes on Linux
    if timed_out:
        return "timeout", wall, stdout, stderr, rss
    if process.returncode != 0:
        return ("memout" if _MEMORY.search(stderr) else "error"), wall, stdout, stderr, rss
    return "solved", wall, stdout, stderr, rss


def query_result(solver, build, query, cache, timeout, memory_mb):
    """The result line of one query"""
    try:
        input_path, text = families.prepare(query, solver.input, cache)
    except Exception as e:  # a conversion that fails is the error of this query
        return {"id": query.id, "family": query.family, "kind": query.kind, "status": "error", "time": 0.0,
                "error": f"input: {e}"}
    argv = solvers.command(solver, input_path, text, memory_mb)
    status, wall, stdout, stderr, rss = run_one(argv, build.directory, timeout, address_space_mb(memory_mb))
    result = {"id": query.id, "family": query.family, "kind": query.kind, "status": status, "time": round(wall, 4),
              "rss_mb": round(rss, 1)}
    if status == "solved":
        try:
            value, fields = solvers.parse(solver, stdout)
        except Exception as e:
            value, fields = None, {}
            stderr = f"parse: {e}\n{stderr}"
        if value is None:
            result["status"] = "error"
            result["error"] = ("no value in the output\n" + stderr)[-2000:]
        else:
            result["value"] = value
            result.update(fields)
    elif status == "error" or status == "memout":
        result["error"] = stderr[-2000:]
    return result


def bench_commit():
    try:
        return subprocess.run(["git", "-C", ROOT, "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def run(solver_names, family_names=None, limit=None, timeout=600, memory_mb=None, jobs=1, machine=None,
        cache=None, results=None, log=print):
    """Runs the queries of `family_names` (all by default; the first `limit` of each with `limit`)
    with each solver of `solver_names`, and returns the paths of the result files"""
    cache = cache or os.path.join(ROOT, ".cache")
    results = results or os.path.join(ROOT, "results")
    machine = machine or machine_name()
    available = solvers.load()
    chosen = [available[name] for name in solver_names]
    selected = family_names or families.names()
    written = []
    for solver in chosen:
        unknown = set(solver.families) - set(families.names())
        if unknown:
            raise SystemExit(f"solver {solver.name}: no families {sorted(unknown)}")
        unknown = set(solver.queries) - set(families.kinds())
        if unknown:
            raise SystemExit(f"solver {solver.name}: no kinds of queries {sorted(unknown)}")
        # The families of the run that the solver runs, and its queries of the kinds it supports; a
        # run is partial when it leaves out some of the queries of its solver
        mine = [f for f in selected if not solver.families or f in solver.families]
        partial = bool(limit) or set(mine) != set(solver.families or families.names())
        qs = []
        for family in mine:
            family_queries = [q for q in families.queries([family]) if not solver.queries or q.kind in solver.queries]
            qs.extend(family_queries[:limit] if limit else family_queries)
        mine = [f for f in mine if any(q.family == f for q in qs)]
        if not mine:
            log(f"{solver.name} runs none of the queries of the families {selected}: skipped")
            continue
        build = solvers.build(solver, cache, log=log)
        directory = os.path.join(results, machine, solver.name)
        os.makedirs(directory, exist_ok=True)
        stem = os.path.join(directory, build.label)
        meta = {
            "solver": solver.name,
            "commit": build.commit,
            "commit_date": build.date,
            "dirty": build.dirty,
            "machine": machine,
            "cpu": cpu_model(),
            "cores": os.cpu_count(),
            "timeout": timeout,
            "memory_mb": memory_mb,
            "address_space_mb": address_space_mb(memory_mb),
            "jobs": jobs,
            "command": solver.run,
            "memory_command": solver.memory or None,
            "input": solver.input,
            "families": mine,
            "query_kinds": sorted({q.kind for q in qs}),
            "limit": limit,
            "partial": partial,
            "queries": len(qs),
            "manifest": families.manifest_hash(qs),
            "bench_commit": bench_commit(),
            "toolchain": build.toolchain or None,
        }
        if build.toolchain:
            # The exact packages of the toolchain, next to the results it made
            locks = os.path.join(results, machine, "toolchains")
            os.makedirs(locks, exist_ok=True)
            with open(os.path.join(locks, build.toolchain + ".txt"), "w") as f:
                f.write(toolchain.lock(toolchain.prefix(cache))[1])
        done = set()
        if os.path.exists(stem + ".json"):
            with open(stem + ".json") as f:
                previous = json.load(f)
            for key in ("timeout", "memory_mb", "address_space_mb", "manifest", "command", "memory_command"):
                if previous.get(key) != meta[key]:
                    raise SystemExit(
                        f"{stem}.json was run with another {key} ({previous.get(key)!r}, now {meta[key]!r}): "
                        "move it away to run again"
                    )
            meta["started"] = previous.get("started")
            if os.path.exists(stem + ".jsonl"):
                with open(stem + ".jsonl") as f:
                    done = {json.loads(line)["id"] for line in f if line.strip()}
        meta.setdefault("started", None)
        meta["started"] = meta["started"] or datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
        meta["complete"] = False
        with open(stem + ".json", "w") as f:
            json.dump(meta, f, indent=2)
        todo = [q for q in qs if q.id not in done]
        log(f"{solver.name} at {build.label} on {machine}: {len(todo)} queries to run ({len(done)} done before)")
        lock = threading.Lock()
        counts = {s: 0 for s in STATUSES}
        with open(stem + ".jsonl", "a") as out, concurrent.futures.ThreadPoolExecutor(max_workers=jobs) as pool:
            futures = [pool.submit(query_result, solver, build, q, cache, timeout, memory_mb) for q in todo]
            for i, future in enumerate(concurrent.futures.as_completed(futures), 1):
                result = future.result()
                with lock:
                    out.write(json.dumps(result) + "\n")
                    out.flush()
                    counts[result["status"]] += 1
                if i % 50 == 0 or i == len(todo):
                    log(f"  {i}/{len(todo)}: " + ", ".join(f"{n} {s}" for s, n in counts.items() if n))
        meta["complete"] = True
        meta["finished"] = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
        with open(stem + ".json", "w") as f:
            json.dump(meta, f, indent=2)
        written.append(stem + ".jsonl")
    return written

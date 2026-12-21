# Schlandals benchmarks

Benchmarks of [Schlandals](https://github.com/aia-uclouvain/schlandals) and of other model
counters: the instances and their queries, the scripts that run them on a machine, the results of
every run, by machine, solver and commit, and the page that shows them (PAR-2 scores and cactus
plots).

## Layout

- `families/<family>/`: a family of benchmarks.
  - `instances/`: its files, in their native format (`.graph`).
  - `queries.csv`: its queries, `id,file,query,sha256`. They are generated once by the seeded
    `make_queries.py` and committed: queries never change, so results stay comparable. The hash
    of each instance tells that a result is about the same file.
  - `family.py`: turns a query into the input of a solver, for each input format a solver can
    take (`FORMATS`). Every solver gets the same pruned problem (see below).
  - `SOURCES.md`: where the instances come from, and what to cite.
- `solvers.toml`: the solvers, with the repository and commit to build, the build commands, the
  command of one query, its input format and how to read its output (see `bench/solvers.py`).
  Schlandals is a solver like the others; a configuration is another entry (`schlandals-cl`).
  `solvers.local.toml`, not committed, adds solvers for local checkouts (`path = ...`).
- `drivers/`: scripts that run one query with a solver that has no command line of its own
  (Schlandals, through its Python API).
- `bench/`: the runner (`python -m bench`).
- `results/<machine>/<solver>/<commit>.jsonl`: one line per query (status, time, value, the
  statistics of the solver), and `<commit>.json`, which describes the run.

## Running

Python 3.10 or later (`pip install -r requirements.txt`), git, and conda, mamba or micromamba
(micromamba needs no root). Nothing else: the compilers and libraries that build the solvers
(Rust, gcc, cmake, boost, GMP, MPFR, FLINT, ...) are in `toolchain/environment.yml`, a conda
environment that `python -m bench toolchain`, or the first run that builds a solver, creates in
`.cache/toolchain/`. Every server then builds with the same versions; the exact packages of a
toolchain are kept in `results/<machine>/toolchains/`, and the results of a run name the toolchain
that built its solver. Changing `environment.yml` makes a new toolchain and rebuilds the solvers.

```
python -m bench run --solvers schlandals --timeout 600 --memory 6000 --jobs 4
python -m bench check          # the values of all the runs agree
python -m bench report         # site/index.html (pip install plotly)
```

`run` builds each solver at its commit (once, in `.cache/`), then runs every query in its own
process with the time limit (seconds) and the memory budget (megabytes). The budget is given to
the solvers that take one, which limit their cache with it (the `memory` arguments in
`solvers.toml`: Schlandals and Ganak), and the address space of the process is limited to 1.2 times
the budget, for the solvers that take none (d4) and those that go beyond theirs. The
machine is named by its host name (`--machine` to choose another). Results are written as the
queries end: an interrupted run, started again with the same settings, goes on where it stopped.
`--families gridkit` and `--limit 20` run a part of the queries; such a run is marked
partial, and the page leaves it out of the comparisons by default. A solver can also be restricted
to some families in `solvers.toml` (`families = [...]`), and to the kinds of queries it supports
(`queries = [...]`, among the `QUERY_KINDS` of the families): it runs only those, its runs are not
partial for that, and the page compares it on those only (no total over the others). The page
compares the solvers on all the queries or on one kind (its "Queries" menu).

Times are wall-clock times of the solver's process, the same measure for every solver. Only runs
of the same machine are compared, and for timings `--jobs` should stay at most half the physical
cores. Commit the results (`results/`) to publish them: the Pages workflow builds the site at each
push.

`drivers/structure.py` measures the structure of the queries with Schlandals
(`schlandals.structure`: the width of the order of the `BEAM_FRONTIER` branching), one CSV line
per query, to relate the results to it. Run it with a Python that has the schlandals package,
such as the one of a build in `.cache/builds/`.

## Families

Both are probabilistic graphs, undirected, with the same queries: for each graph, 5 two-terminal
queries (a source and a target, kind `two-terminal`) and 2 K-terminal queries for K = 5 and K = 10
(a source and K targets, kind `k-terminal`), drawn at random among its nodes. The value of a query is the probability that the
source does not reach every target: one minus the two-terminal or K-terminal reliability.

| Family | Graphs | Queries | Edge probabilities |
|---|---|---|---|
| `gridkit` | the high-voltage power grids of European countries and North-American states (Gridkit) | 767 | their own |
| `topology-zoo` | the 276 telecommunication networks of the Internet Topology Zoo | 2387 | 0.875 for every edge (a failure probability of 0.125) |

## Fairness

Every solver gets the same problem for a query, pruned to what can matter:

a graph is cut down to the edges that can be on a path from the source to a target. Schlandals
does this by its propagation, so without pruning the comparison would favour it.

## Solvers

| Solver | Input | Value |
|---|---|---|
| `schlandals`, `schlandals-cl`, `schlandals-beam` | the native files, read by its Python API (`drivers/run_schlandals.py`) | its estimate |
| `d4` | `mcc`: the format of the Model Counting Competition | its weighted count, in floating point: its version for the Model Counting Competition 2024, with its fixed configuration |
| `ganak` | `mcc` | its weighted count, in MPFR floating point (`--mode 7`) |
| `graphillion` | the native files, read by its driver (`drivers/run_graphillion.py`) | one minus its K-terminal reliability (frontier-based search on decision diagrams), in floating point |
| `problog` | the native files, as a ProbLog program (`drivers/run_problog.py`) | one minus the probability of the query, compiled into an SDD, in floating point |

In the `mcc` format, a probabilistic graph is a projected weighted model counting problem (the
edges weighted, the nodes projected away). The building notes of d4 (PaToH,
memory) and Ganak (FLINT) are in `solvers.toml`. `python -m bench check` compares their values with
those of Schlandals.

With a time limit of 10 minutes, a full run of one solver can take long; `--jobs` and
`--families` split it.

## Adding a family

Make a folder in `families/` with the instances, a seeded `make_queries.py` that writes
`queries.csv`, a `family.py` with `FORMATS` and `VERSION` (bump it when a conversion changes, so
that the cached inputs are made again), and a `SOURCES.md`. Add the queries once: later, only
append new instances, and check that the existing lines did not move.

## Adding a solver

Add an entry to `solvers.toml` with its repository, commit, build, run command, input format and
output parser. If no family has its input format yet, add the conversion to the `FORMATS` of each
family it should run on. To benchmark a new commit of any solver, change its `commit` and run
again; the results of the previous commits stay.

"""python -m bench run | check | report (see README.md)"""

import argparse
import sys

import os

from . import ROOT, check, report, results, run, toolchain


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m bench")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("run", help="run the queries with solvers")
    p.add_argument("--solvers", required=True, help="comma-separated names from solvers.toml")
    p.add_argument("--families", help="comma-separated families (all by default)")
    p.add_argument("--limit", type=int, help="the first N queries of each family only (a partial run)")
    p.add_argument("--timeout", type=float, default=600, help="seconds per query (600)")
    p.add_argument("--memory", type=int, help="the memory budget of a query in megabytes, given to the solvers; the address space is "
                   "limited to 1.2 times it (none)")
    p.add_argument("--jobs", type=int, default=1, help="queries run at once (1)")
    p.add_argument("--machine", help="the machine name of the results (the host name)")
    p = sub.add_parser("check", help="check that the solved values agree across runs")
    p.add_argument("--tolerance", type=float, default=1e-6)
    p.add_argument("--machine", help="only the runs of this machine")
    sub.add_parser("toolchain", help="create the toolchain that builds the solvers (toolchain/environment.yml)")
    p = sub.add_parser("report", help="write the static site")
    p.add_argument("--out", help="the folder of the site (site/)")
    args = parser.parse_args(argv)

    if args.command == "run":
        run.run(
            args.solvers.split(","),
            args.families.split(",") if args.families else None,
            limit=args.limit,
            timeout=args.timeout,
            memory_mb=args.memory,
            jobs=args.jobs,
            machine=args.machine,
        )
    elif args.command == "check":
        runs = [r for r in results.load() if not args.machine or r.meta["machine"] == args.machine]
        found = check.disagreements(runs, args.tolerance)
        for query, values in found:
            print(query)
            for name, value in sorted(values.items()):
                print(f"    {value!r:>24}  {name}")
        print(f"{len(found)} queries whose values disagree, over {len(runs)} runs")
        return 1 if found else 0
    elif args.command == "toolchain":
        print(toolchain.ensure(os.path.join(ROOT, ".cache")))
    elif args.command == "report":
        print(report.write(args.out))
    return 0


if __name__ == "__main__":
    sys.exit(main())

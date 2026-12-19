"""The toolchain: the compilers and libraries that build the solvers, in a conda environment.

`toolchain/environment.yml` lists them, from conda-forge, so that a server without them, and
without root, can build every solver, and every server builds with the same versions (a compiler
can change the timings). The environment is created once in `.cache/toolchain/` with the conda,
mamba or micromamba found on the machine, and created again when `environment.yml` changes.

The builds do not activate it (activation would add conda's own compilation flags, such as
`-O2 -march=nocona`, to every solver): they get its programs first in `PATH`, its headers and
libraries in `CPATH` and `LIBRARY_PATH`, its prefix in `CMAKE_PREFIX_PATH`, and an rpath to its
libraries in `LDFLAGS`, so that the programs built run without it. `CONDA_PREFIX` and
`VIRTUAL_ENV` are removed, and so are the paths and flags of the shell (`CPPFLAGS`, `LDFLAGS`,
`LD_LIBRARY_PATH`, ..., which an active conda environment sets), so that the builds see this
environment only, and
`CMAKE_POLICY_VERSION_MINIMUM` lets CMake 4 configure the projects written for a CMake older than
3.5.

The exact packages of an environment (`conda list --explicit`) are its lock; its hash names the
toolchain of a run in the results, and the lock is kept in `results/<machine>/toolchains/`.
"""

import hashlib
import os
import shutil
import subprocess

from . import ROOT

ENVIRONMENT = os.path.join(ROOT, "toolchain", "environment.yml")


def spec_hash(path=None):
    """The hash of the environment file: a new one makes a new environment"""
    with open(path or ENVIRONMENT, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()[:12]


def prefix(cache):
    return os.path.join(cache, "toolchain")


def conda_executable():
    """The conda, mamba or micromamba of the machine, as (path, kind)"""
    candidates = []
    for variable in ("MAMBA_EXE", "CONDA_EXE"):
        if os.environ.get(variable):
            candidates.append(os.environ[variable])
    for name in ("mamba", "conda", "micromamba"):
        found = shutil.which(name)
        if found:
            candidates.append(found)
    for path in candidates:
        if os.path.isfile(path) and os.access(path, os.X_OK):
            kind = "micromamba" if os.path.basename(path).startswith("micromamba") else "conda"
            return path, kind
    raise SystemExit(
        "building the solvers needs conda, mamba or micromamba to create the toolchain "
        "(toolchain/environment.yml): install one (micromamba needs no root), or set CONDA_EXE"
    )


def ensure(cache, environment=None, log=print):
    """Creates the toolchain if it does not exist, or if its environment file changed, and
    returns its prefix"""
    environment = environment or ENVIRONMENT
    target = prefix(cache)
    stamp = os.path.join(target, ".bench-environment")
    wanted = spec_hash(environment)
    if os.path.exists(stamp) and open(stamp).read().strip() == wanted:
        return target
    if os.path.exists(target):
        log(f"the toolchain changed: creating it again in {target}")
        shutil.rmtree(target)
    executable, kind = conda_executable()
    log(f"creating the toolchain in {target} with {executable} (once; it takes a few minutes)")
    if kind == "micromamba":
        command = [executable, "create", "--yes", "--prefix", target, "--file", environment]
    else:
        command = [executable, "env", "create", "--prefix", target, "--file", environment]
    subprocess.run(command, check=True, env=_without_environments(os.environ))
    lock = subprocess.run(
        [executable, "list", "--prefix", target, "--explicit"],
        check=True, capture_output=True, text=True, env=_without_environments(os.environ),
    ).stdout
    with open(os.path.join(target, "lock.txt"), "w") as f:
        f.write(lock)
    with open(stamp, "w") as f:
        f.write(wanted)
    return target


def lock(target):
    """(hash, text) of the exact packages of the toolchain at `target`"""
    path = os.path.join(target, "lock.txt")
    text = open(path).read() if os.path.exists(path) else ""
    return hashlib.sha256(text.encode()).hexdigest()[:12], text


def _without_environments(env):
    env = dict(env)
    for variable in ("CONDA_PREFIX", "VIRTUAL_ENV", "CONDA_DEFAULT_ENV", "CONDA_SHLVL"):
        env.pop(variable, None)
    return env


# Variables of the shell that would point a build at other headers, libraries or flags (an active
# conda environment sets several of them): a build gets the toolchain's only
_FOREIGN = ("CPATH", "C_INCLUDE_PATH", "CPLUS_INCLUDE_PATH", "LIBRARY_PATH", "LD_LIBRARY_PATH",
            "CMAKE_PREFIX_PATH", "PKG_CONFIG_PATH", "CFLAGS", "CXXFLAGS", "CPPFLAGS", "LDFLAGS",
            "CC", "CXX")


def build_environment(target, base=None):
    """The environment variables of a build with the toolchain at `target`"""
    env = _without_environments(base if base is not None else os.environ)
    for variable in _FOREIGN:
        env.pop(variable, None)
    bin_dir, include, lib = (os.path.join(target, d) for d in ("bin", "include", "lib"))

    def prepend(variable, value):
        env[variable] = value + (os.pathsep + env[variable] if env.get(variable) else "")

    prepend("PATH", bin_dir)
    prepend("CPATH", include)
    prepend("LIBRARY_PATH", lib)
    prepend("CMAKE_PREFIX_PATH", target)
    prepend("PKG_CONFIG_PATH", os.path.join(lib, "pkgconfig"))
    env["LDFLAGS"] = f"-L{lib} -Wl,-rpath,{lib}"
    for variable, name in (("CC", "gcc"), ("CXX", "g++")):
        compiler = os.path.join(bin_dir, name)
        if os.path.exists(compiler):
            env[variable] = compiler
    if "CC" in env and env["CC"].startswith(target):
        # Rust links with the C compiler of the toolchain, and finds its libraries
        env["CARGO_TARGET_X86_64_UNKNOWN_LINUX_GNU_LINKER"] = env["CC"]
    # CMake 4 refuses projects that ask for a CMake older than 3.5 (d4 and its dependency bipe
    # ask for 3.1), unless this sets the oldest policies it applies; older CMakes ignore it
    env.setdefault("CMAKE_POLICY_VERSION_MINIMUM", "3.5")
    env["BENCH_TOOLCHAIN"] = target
    return env

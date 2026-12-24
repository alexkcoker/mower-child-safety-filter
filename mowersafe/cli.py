"""Command line entry point: ``mowersafe <command>``. Simulation only.

    mowersafe demo        render every demo video into demo_output/
    mowersafe check       quick tests plus a small results run (about 1-2 min)
    mowersafe test        full test suite
    mowersafe reproduce   regenerate every result and compare with the committed summary
    mowersafe replay LOG  re-run the gateway and filter on a recorded log

Pure Python (no shell scripts), so it runs the same on Windows, macOS and
Linux. It needs a source checkout (``pip install -e .``), because the
committed results and docs live next to the package.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _need_checkout():
    if not (ROOT / "scripts").is_dir() or not (ROOT / "results").is_dir():
        sys.exit("mowersafe: run this from a source checkout installed with `pip install -e .`")


def _env():
    e = dict(os.environ)
    for k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
        e.setdefault(k, "1")
    e["PYTHONPATH"] = str(ROOT) + os.pathsep + e.get("PYTHONPATH", "")
    return e


def _run(args):
    return subprocess.run([sys.executable, *args], cwd=ROOT, env=_env()).returncode


def cmd_demo(a):
    _need_checkout()
    t0 = time.time()
    args = ["scripts/make_demo.py", "--out", str(Path(a.out).resolve())]
    if a.only:
        args += ["--only", a.only]
    if a.gif:
        args += ["--gif"]
    rc = _run(args)
    if rc == 0:
        print(f"\nDemo videos written to {Path(a.out).resolve()} in {time.time() - t0:.0f} s (simulation only).")
    return rc


def cmd_check(a):
    _need_checkout()
    t0 = time.time()
    rc = _run(["-m", "pytest", "-q", "-m", "not slow", "tests"])
    if rc != 0:
        print("CHECK FAILED: tests")
        return rc
    rc = _run(["scripts/check_run.py"])
    print(("CHECK PASSED" if rc == 0 else "CHECK FAILED") + f" in {time.time() - t0:.0f} s")
    return rc


def cmd_test(a):
    _need_checkout()
    return _run(["-m", "pytest", "-q", "tests"])


def cmd_reproduce(a):
    _need_checkout()
    args = ["scripts/reproduce.py"]
    if a.sample:
        args.append("--sample")
    if a.quick:
        args.append("--quick")
    return _run(args)


def cmd_replay(a):
    from .replay import main as replay_main
    return replay_main([a.log] + (["--verbose"] if a.verbose else []))


def main(argv=None):
    ap = argparse.ArgumentParser(prog="mowersafe", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("demo", help="render the demo videos (simulation)")
    p.add_argument("--out", default="demo_output")
    p.add_argument("--only", default="", help="comma-separated clip names")
    p.add_argument("--gif", action="store_true", help="also write the README GIFs")
    p.set_defaults(f=cmd_demo)
    p = sub.add_parser("check", help="quick tests and a small results run")
    p.set_defaults(f=cmd_check)
    p = sub.add_parser("test", help="full test suite")
    p.set_defaults(f=cmd_test)
    p = sub.add_parser("reproduce", help="regenerate results and compare with the committed summary")
    p.add_argument("--sample", action="store_true",
                   help="re-run a fixed sample of held-out trials and compare row by row (minutes, not hours)")
    p.add_argument("--quick", action="store_true", help="every suite at small n (smoke test, no comparison)")
    p.set_defaults(f=cmd_reproduce)
    p = sub.add_parser("replay", help="replay a recorded log through the gateway and filter")
    p.add_argument("log")
    p.add_argument("--verbose", action="store_true")
    p.set_defaults(f=cmd_replay)
    a = ap.parse_args(argv)
    sys.exit(a.f(a))


if __name__ == "__main__":
    main()

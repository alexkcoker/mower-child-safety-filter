#!/usr/bin/env python3
"""Small results run for `mowersafe check` (simulation only): re-runs a
spread of committed held-out trials from every suite and confirms each one
reproduces exactly, then prints a short headline table from the committed
summary."""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from reproduce import check_sample  # noqa: E402


def main():
    rc = check_sample(limit=int(os.environ.get("MOWERSAFE_CHECK_N", "30")))
    S = json.load(open(os.path.join(ROOT, "results", "summary.json")))
    print("\nCommitted headline (simulation, 5000 held-out trials per cell):")
    for sc, name in (("runs_at", "Child runs at mower"), ("dart", "Sudden turn"), ("passes", "Child passes")):
        cells = []
        for c, cn in (("none", "no filter"), ("fixed8", "fixed 8 m"), ("pcbf", "predictive CBF")):
            e = S["main"][f"{sc}|{c}"]
            met = "unneeded" if sc == "passes" else "harm"
            cells.append(f"{cn} {100 * e[met]['p']:.1f}%")
        print(f"  {name:22s} {'stops' if sc == 'passes' else 'harm '}: " + ", ".join(cells))
    return rc


if __name__ == "__main__":
    sys.exit(main())

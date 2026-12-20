#!/usr/bin/env python3
"""Quick check (about 2.5 min on a 16-core machine): unit, property and gateway
tests, then every experiment suite at small n into results_quick/.

    python3 scripts/quickcheck.py
"""
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
t0 = time.time()
# run_all.py runs the full test suite first (results_quick/pytest.xml) and
# stops the check if any test fails
steps = [[sys.executable, "scripts/run_all.py", "--quick"],
         [sys.executable, "scripts/report.py", "--dir", "results_quick"]]
for cmd in steps:
    print("$", " ".join(cmd[1:]), flush=True)
    r = subprocess.run(cmd, cwd=ROOT)
    if r.returncode != 0:
        print("QUICK CHECK FAILED at:", " ".join(cmd[1:]))
        sys.exit(r.returncode)
print(f"QUICK CHECK PASSED in {time.time()-t0:.0f} s. Small-n tables: results_quick/tables/ "
      "(numbers differ from results/ because n is small).")

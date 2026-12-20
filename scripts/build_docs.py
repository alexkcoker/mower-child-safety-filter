#!/usr/bin/env python3
"""Fill docs/templates/*.md with numbers from results/summary.json and the
generated tables, writing submission/*.md (and README.md). A placeholder
that refers to a missing number raises an error: no number is typed by hand.

    python3 scripts/build_docs.py [--dir results]
"""
import argparse
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default="results")
    a = ap.parse_args()
    D = os.path.join(ROOT, a.dir)
    S = json.load(open(os.path.join(D, "summary.json")))
    meta = json.load(open(os.path.join(D, "run_meta.json")))

    def get(section, key, metric=None):
        e = S[section][key]
        return e[metric] if metric else e

    def R(section, key, metric="harm", d=1):
        e = get(section, key, metric)
        if e["n"] == 0:
            raise KeyError(f"empty {section} {key} {metric}")
        return f"{100*e['p']:.{d}f}% (95% CI {100*e['lo']:.{d}f}-{100*e['hi']:.{d}f}%, n = {e['n']})"

    def P(section, key, metric="harm", d=1):
        return f"{100*get(section, key, metric)['p']:.{d}f}%"

    def UB(section, key, metric="harm", d=1):
        return f"{100*get(section, key, metric)['hi']:.{d}f}%"

    def N(section, key, metric="harm"):
        return f"{get(section, key, metric)['n']:,}"

    def K(section, key, metric="harm"):
        return f"{get(section, key, metric)['k']:,}"

    def C(section, key, cls):
        return str(S[section].get(key, {}).get(cls, 0))

    def CT(section, key):
        return str(sum(S[section].get(key, {}).values()))

    def F(x, d=2):
        return f"{float(x):.{d}f}"

    def TABLE(name):
        return open(os.path.join(D, "tables", f"{name}.md")).read().strip()

    def META(k):
        return str(meta[k])

    def TESTS(k="tests"):
        import xml.etree.ElementTree as ET
        root = ET.parse(os.path.join(D, "pytest.xml")).getroot()
        ts = root if root.tag == "testsuite" else root.find("testsuite")
        if k == "passed":
            return str(int(ts.get("tests")) - int(ts.get("failures")) - int(ts.get("errors")) - int(ts.get("skipped")))
        return str(ts.get(k))

    ns = dict(TESTS=TESTS, R=R, P=P, UB=UB, N=N, K=K, C=C, CT=CT, F=F, TABLE=TABLE, META=META, S=S)
    tdir = os.path.join(ROOT, "docs", "templates")
    for fn in sorted(os.listdir(tdir)):
        if not fn.endswith(".md"):
            continue
        src = open(os.path.join(tdir, fn)).read()

        def sub(m):
            return str(eval(m.group(1), {"__builtins__": {}}, ns))
        out = re.sub(r"\{\{(.+?)\}\}", sub, src, flags=re.S)
        dest = os.path.join(ROOT, "README.md") if fn == "README.md" else (
            os.path.join(ROOT, "submission", "demo", "VOICEOVER.md") if fn == "VOICEOVER.md" else
            os.path.join(ROOT, "submission", fn))
        with open(dest, "w") as f:
            f.write(out)
        print("wrote", os.path.relpath(dest, ROOT))


if __name__ == "__main__":
    sys.exit(main())

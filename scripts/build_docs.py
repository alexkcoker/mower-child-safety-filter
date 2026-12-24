#!/usr/bin/env python3
"""Fill templates/ (*.md, *.html) with numbers from results/summary.json and
the generated tables, writing docs/ (and README.md, READY_TO_SUBMIT.md at the root). A placeholder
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
        if metric and metric not in e and "n" in e:
            return e            # sections that store a single rate per key
        return e[metric] if metric else e

    def R(section, key, metric="harm", d=1):
        e = get(section, key, metric)
        if e["n"] == 0:
            raise KeyError(f"empty {section} {key} {metric}")
        return f"{100*e['p']:.{d}f}% (95% CI {100*e['lo']:.{d}f}-{100*e['hi']:.{d}f}%, n = {e['n']})"

    def Z(section, key, metric="harm", d=1):
        """A rate with its trial count; a zero count shows the 95% upper bound."""
        e = get(section, key, metric)
        if e["n"] == 0:
            raise KeyError(f"empty {section} {key} {metric}")
        if e["k"] == 0:
            return f"0 of {e['n']:,} (95% upper bound {100*e['hi']:.2f}%)"
        return f"{100*e['p']:.{d}f}% of {e['n']:,} (95% CI {100*e['lo']:.{d}f}-{100*e['hi']:.{d}f}%)"

    def RATE(e, d=1):
        if e["k"] == 0:
            return f"0 of {e['n']:,} (95% upper bound {100*e['hi']:.2f}%)"
        return f"{100*e['p']:.{d}f}% of {e['n']:,}"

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

    def BAND(c, tb, offs=(6, 7, 8, 9), metric="unneeded"):
        """Lowest-highest rate over passing distances in the unneeded-stop grid."""
        v = [100 * S["nuis"][f"grid|passes|{c}|{tb}|{o}"][metric]["p"] for o in offs]
        return f"{min(v):.1f}-{max(v):.1f}%"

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
        if k in ("fuzz_commands", "fuzz_accepted"):
            # summed over the fuzz tests that passed (properties recorded by the tests)
            tot = 0
            for tc in ts.iter("testcase"):
                if tc.find("failure") is not None or tc.find("error") is not None:
                    continue
                for pr in tc.iter("property"):
                    if pr.get("name") == k:
                        tot += int(pr.get("value"))
            return f"{tot:,}"
        if k == "passed":
            return str(int(ts.get("tests")) - int(ts.get("failures")) - int(ts.get("errors")) - int(ts.get("skipped")))
        return str(ts.get(k))

    def PERSIST():
        ci = S.get("c_investigation", {})
        rows = ci.get("persist_cases", [])
        if not rows:
            return "None remain."
        names = {"a_unavoidable": "(a) unavoidable", "b_perception_never_told": "(b) never told",
                 "b_perception_told_too_late": "(b) told too late", "c_filter": "(c) filter error",
                 "no_harm": "no harm on re-run"}
        cls = ", ".join(f"{v} {names.get(k, k)}" for k, v in sorted(ci["persist_classes"].items()))
        out = [f"Classified again with the assumptions restored, they are: {cls}."]
        still = ci.get("persist_still_c", [])
        if still:
            out += ["", "The ones that remain filter errors inside every listed assumption are open issues:", ""]
            for r in still:
                out.append(f"  * {r['controller']}, combined trial {r['idx']} (seed {r['seed']}), {r['scenario']}")
        else:
            out.append(" None of them is a filter error inside the filter's assumptions.")
        return "\n".join(out)

    ns = dict(BAND=BAND, PERSIST=PERSIST, TESTS=TESTS, Z=Z, RATE=RATE, R=R, P=P, UB=UB, N=N, K=K, C=C, CT=CT, F=F, TABLE=TABLE, META=META, S=S)
    tdir = os.path.join(ROOT, "templates")
    files = []
    for dp, _, fns in os.walk(tdir):
        for f in fns:
            if f.endswith((".md", ".html")):
                files.append(os.path.relpath(os.path.join(dp, f), tdir))
    for fn in sorted(files):
        src = open(os.path.join(tdir, fn)).read()

        def cond(m):
            # <!--IF key-->shown when S has key<!--ELSE-->otherwise<!--END-->
            return m.group(2) if m.group(1) in S else (m.group(3) or "")
        src = re.sub(r"<!--IF (\w+)-->(.*?)(?:<!--ELSE-->(.*?))?<!--END-->", cond, src, flags=re.S)

        def sub(m):
            try:
                return str(eval(m.group(1), {"__builtins__": {"len": len, "round": round, "sum": sum, "max": max, "min": min, "sorted": sorted}}, ns))
            except Exception as e:
                raise SystemExit(f"{fn}: cannot fill {{{{{m.group(1).strip()}}}}}: {e!r}")
        out = re.sub(r"\{\{(.+?)\}\}", sub, src, flags=re.S)
        dest = os.path.join(ROOT, fn) if fn in ("README.md", "READY_TO_SUBMIT.md") else os.path.join(ROOT, "docs", fn)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        with open(dest, "w") as f:
            f.write(out)
        print("wrote", os.path.relpath(dest, ROOT))


if __name__ == "__main__":
    sys.exit(main())

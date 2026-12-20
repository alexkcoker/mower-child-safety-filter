"""Statistics helpers."""
import math

import numpy as np


def wilson(k: int, n: int, z: float = 1.959964):
    """Wilson score 95% interval for a binomial proportion."""
    if n == 0:
        return (float("nan"), float("nan"), float("nan"))
    p = k / n
    den = 1 + z * z / n
    c = (p + z * z / (2 * n)) / den
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return (p, max(0.0, c - h), min(1.0, c + h))


def fmt_rate(k, n, digits=1):
    p, lo, hi = wilson(k, n)
    return f"{100*p:.{digits}f}% [{100*lo:.{digits}f}, {100*hi:.{digits}f}]"


def pct(xs, q):
    xs = [x for x in xs if x == x and math.isfinite(x)]
    return float(np.percentile(xs, q)) if xs else float("nan")

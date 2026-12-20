"""Reachable set of a person with BOTH a speed limit and an acceleration limit.

A person starts at p0 with velocity in the disk D(v0, e_v) (estimate plus
uncertainty; e_v = inf when the velocity is unknown) and moves with
|v| <= V and |dv/dt| <= A. The set R(s) of positions reachable at time s is
convex (linear dynamics, convex constraints), so for any unit vector n

    dist(q, R(s)) >= n.(q - p0) - h_n(s),     h_n(s) = max over R(s) of n.(x - p0).

h_n(s) = integral over [0, s] of the largest n.v(t) the person can have at time t.
At time t the velocity lies in D(v0, e_v + A t) intersected with D(0, V), so

    g_n(t) = max { n.v : v in D(v0, e_v + A t) and |v| <= V }

is an upper bound on n.v(t), and h_n(s) <= integral of g_n. g_n has a closed
form (max of a linear function over the intersection of two disks).
Taking the max over a finite set of directions n gives a lower bound on the
distance: never larger than the true distance, so the filter stays sound.

This is tighter than the max of the two separate balls used before (speed
ball |q - p0| - V s, acceleration ball |q - p0 - v0 s| - A s^2/2 - e_v s): a
child running sideways must first change direction, and while doing so
cannot exceed V.

The same functions give the ground-truth "in danger" test used to label
stops (mowersafe/danger.py): there the velocity is exact (e_v = 0) and an
inner bound (concrete trajectories that obey both limits) brackets the answer.
"""
from __future__ import annotations

import math

import numpy as np

_DIRS = {}


def directions(n: int) -> np.ndarray:
    if n not in _DIRS:
        a = np.linspace(-math.pi, math.pi, n, endpoint=False)
        _DIRS[n] = np.stack([np.cos(a), np.sin(a)], axis=1)
    return _DIRS[n]


def support_rate(dirs, v0, e_v, A, V, t):
    """g_n(t) for every direction (rows of dirs) and every time in t.

    Returns array (N, M). v0 = (vx, vy); e_v = inf means velocity unknown."""
    t = np.asarray(t, dtype=float)
    N, M = dirs.shape[0], t.shape[0]
    if not math.isfinite(e_v):
        return np.full((N, M), float(V))
    v0 = np.asarray(v0, dtype=float)
    r = e_v + A * t                                # (M,)
    v0n = dirs @ v0                                # (N,)
    d0sq = float(v0 @ v0)
    d0 = math.sqrt(d0sq)
    R = r[None, :]
    # case 1: the top of D(v0, r) in direction n is inside the speed disk
    c1 = d0sq + 2 * R * v0n[:, None] + R ** 2 <= V * V + 1e-12
    val1 = v0n[:, None] + R
    # case 2: the top of the speed disk in direction n is inside D(v0, r)
    c2 = V * V - 2 * V * v0n[:, None] + d0sq <= R ** 2 + 1e-12
    out = np.where(c1, val1, np.where(c2, float(V), float(V)))
    if d0 > 1e-9:
        # case 3: maximum at one of the two circle intersection points
        a = (V * V - r ** 2 + d0sq) / (2 * d0)                 # (M,)
        h2 = V * V - a ** 2
        hh = np.sqrt(np.maximum(h2, 0.0))
        ux, uy = v0[0] / d0, v0[1] / d0
        nu = dirs[:, 0] * ux + dirs[:, 1] * uy                 # n . u
        nperp = np.abs(-dirs[:, 0] * uy + dirs[:, 1] * ux)    # |n . u_perp|
        val3 = a[None, :] * nu[:, None] + hh[None, :] * nperp[:, None]
        use3 = ~c1 & ~c2 & (h2 >= 0)[None, :]
        out = np.where(use3, np.minimum(val3, V), out)
        # empty intersection (estimate inconsistent with |v| <= V): fall back to V
    return out


def support_table(dirs, v0, e_v, A, V, s_max, ds):
    """Upper bounds on h_n at s_j = j*ds, j = 0..J (right Riemann sum of the
    non-decreasing g_n). Returns (H (N, J+1), ds)."""
    J = max(1, int(math.ceil(s_max / ds)) + 1)
    t = np.arange(J + 1) * ds
    g = support_rate(dirs, v0, e_v, A, V, t)
    H = np.zeros((dirs.shape[0], J + 1))
    H[:, 1:] = np.cumsum(g[:, 1:], axis=1) * ds
    return H


def lower_distance(qx, qy, s, p0, v0, e_v, A, V, n_dirs=48, ds=0.02):
    """Lower bound on dist(q, R(s)) for arrays qx, qy, s of equal shape.

    For s between grid points s_{j-1} < s <= s_j:  h(s) <= h_upper(s_j) + V (s_j - s)."""
    dirs = directions(n_dirs)
    s = np.asarray(s, dtype=float)
    smax = float(np.max(s)) if s.size else 0.0
    H = support_table(dirs, v0, e_v, A, V, smax, ds)
    j = np.clip(np.ceil(s / ds - 1e-9).astype(int), 0, H.shape[1] - 1)
    dx = np.asarray(qx, dtype=float) - p0[0]
    dy = np.asarray(qy, dtype=float) - p0[1]
    shape = dx.shape
    P = dirs @ np.stack([dx.ravel(), dy.ravel()])                  # (N, Q)
    P -= H[:, j.ravel()]
    out = P.max(axis=0) - V * (j * ds - s).ravel()
    return out.reshape(shape)


def inner_min_distance(qx, qy, s, p0, v0, A, V, n_dirs=256):
    """Upper bound on min over samples of dist(q(s), R(s)): the closest any of a
    family of concrete trajectories (obeying both limits) gets to q(s).

    Families: (1) velocity moves in a straight line toward V*u at rate A, then
    holds V*u; (2) constant thrust direction e at rate A until |v| = V, then
    holds that velocity. Both respect |v| <= V and |a| <= A exactly."""
    dirs = directions(n_dirs)
    s = np.asarray(s, dtype=float).ravel()
    qx = np.asarray(qx, dtype=float).ravel()
    qy = np.asarray(qy, dtype=float).ravel()
    v0 = np.asarray(v0, dtype=float)
    best = np.inf
    S = s[None, :]
    # family 1
    W = V * dirs - v0[None, :]                        # (N,2)
    L = np.linalg.norm(W, axis=1)
    L = np.where(L < 1e-12, 1e-12, L)
    wh = W / L[:, None]
    ts = (L / A)[:, None]
    sa = np.minimum(S, ts)
    px = p0[0] + v0[0] * sa + wh[:, 0:1] * A * sa ** 2 / 2 + V * dirs[:, 0:1] * np.maximum(S - ts, 0)
    py = p0[1] + v0[1] * sa + wh[:, 1:2] * A * sa ** 2 / 2 + V * dirs[:, 1:2] * np.maximum(S - ts, 0)
    best = min(best, float(np.min(np.hypot(px - qx[None, :], py - qy[None, :]))))
    # family 2: v(t) = v0 + A e t until |v| = V at t1
    b = dirs @ v0                                      # e . v0
    c = float(v0 @ v0) - V * V
    disc = np.maximum(b * b - c, 0.0)
    t1 = ((-b + np.sqrt(disc)) / A)[:, None]           # >= 0 when |v0| <= V
    t1 = np.maximum(t1, 0.0)
    sa = np.minimum(S, t1)
    vx1 = v0[0] + A * dirs[:, 0:1] * t1
    vy1 = v0[1] + A * dirs[:, 1:2] * t1
    px = p0[0] + v0[0] * sa + A * dirs[:, 0:1] * sa ** 2 / 2 + vx1 * np.maximum(S - t1, 0)
    py = p0[1] + v0[1] * sa + A * dirs[:, 1:2] * sa ** 2 / 2 + vy1 * np.maximum(S - t1, 0)
    best = min(best, float(np.min(np.hypot(px - qx[None, :], py - qy[None, :]))))
    return best

"""Fit piecewise cubic Bezier curves to pixel polylines.

Implements Philip J. Schneider's algorithm ("An Algorithm for Automatically
Fitting Digitized Curves", Graphics Gems, 1990): fit one cubic by least squares,
refine the parametrisation with Newton-Raphson, and split at the point of
maximum error when the fit is still outside the tolerance.
"""

import numpy as np

MAX_REPARAM_ITERATIONS = 8


def _normalize(v: np.ndarray) -> np.ndarray:
    n = np.linalg.norm(v)
    return v / n if n > 1e-12 else v


def _bezier(ctrl: np.ndarray, u: np.ndarray) -> np.ndarray:
    u = u[:, None]
    mu = 1 - u
    return mu**3 * ctrl[0] + 3 * mu**2 * u * ctrl[1] + 3 * mu * u**2 * ctrl[2] + u**3 * ctrl[3]


def _bezier_d1(ctrl: np.ndarray, u: np.ndarray) -> np.ndarray:
    u = u[:, None]
    mu = 1 - u
    return 3 * mu**2 * (ctrl[1] - ctrl[0]) + 6 * mu * u * (ctrl[2] - ctrl[1]) + 3 * u**2 * (ctrl[3] - ctrl[2])


def _bezier_d2(ctrl: np.ndarray, u: np.ndarray) -> np.ndarray:
    u = u[:, None]
    return 6 * (1 - u) * (ctrl[2] - 2 * ctrl[1] + ctrl[0]) + 6 * u * (ctrl[3] - 2 * ctrl[2] + ctrl[1])


def _chord_params(pts: np.ndarray) -> np.ndarray:
    d = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(pts, axis=0), axis=1))])
    return d / d[-1]


def line_segment(p0: np.ndarray, p3: np.ndarray) -> np.ndarray:
    """A straight line expressed as a cubic (control points at thirds).

    With this placement the t^2 and t^3 coefficients are exactly zero, so the
    Desmos output collapses to a short linear expression.
    """
    return np.array([p0, p0 + (p3 - p0) / 3, p0 + 2 * (p3 - p0) / 3, p3])


def _generate(pts, u, t1, t2):
    """Least-squares cubic through pts[0] and pts[-1] with fixed end tangents."""
    p0, p3 = pts[0], pts[-1]
    uu = u[:, None]
    mu = 1 - uu
    b0, b1, b2, b3 = mu**3, 3 * mu**2 * uu, 3 * mu * uu**2, uu**3
    a1, a2 = b1 * t1, b2 * t2
    c = np.array([[np.sum(a1 * a1), np.sum(a1 * a2)], [np.sum(a1 * a2), np.sum(a2 * a2)]])
    tmp = pts - (b0 + b1) * p0 - (b2 + b3) * p3
    x = np.array([np.sum(a1 * tmp), np.sum(a2 * tmp)])

    seg_len = np.linalg.norm(p3 - p0)
    det = c[0, 0] * c[1, 1] - c[0, 1] * c[1, 0]
    alpha_l = alpha_r = 0.0
    if abs(det) > 1e-12:
        alpha_l = (x[0] * c[1, 1] - x[1] * c[0, 1]) / det
        alpha_r = (c[0, 0] * x[1] - c[1, 0] * x[0]) / det
    # Degenerate or nonsensical solution: fall back to the Wu/Barsky heuristic.
    eps = 1e-6 * seg_len
    if alpha_l < eps or alpha_r < eps:
        alpha_l = alpha_r = seg_len / 3
    return np.array([p0, p0 + t1 * alpha_l, p3 + t2 * alpha_r, p3])


def _max_error(pts, ctrl, u):
    d = np.sum((_bezier(ctrl, u) - pts) ** 2, axis=1)
    i = int(np.argmax(d[1:-1])) + 1
    return d[i], i


def _reparameterize(pts, ctrl, u):
    diff = _bezier(ctrl, u) - pts
    d1 = _bezier_d1(ctrl, u)
    d2 = _bezier_d2(ctrl, u)
    num = np.sum(diff * d1, axis=1)
    den = np.sum(d1 * d1, axis=1) + np.sum(diff * d2, axis=1)
    step = np.divide(num, den, out=np.zeros_like(num), where=np.abs(den) > 1e-12)
    return np.clip(u - step, 0.0, 1.0)


def _max_deviation_from_chord(pts: np.ndarray) -> float:
    p0, p1 = pts[0], pts[-1]
    d = p1 - p0
    n = np.linalg.norm(d)
    if n < 1e-12:
        return float(np.max(np.linalg.norm(pts - p0, axis=1)))
    return float(np.max(np.abs(d[0] * (pts[:, 1] - p0[1]) - d[1] * (pts[:, 0] - p0[0])) / n))


def _fit(pts, t1, t2, tol, out):
    if len(pts) == 2 or _max_deviation_from_chord(pts) <= tol:
        out.append(line_segment(pts[0], pts[-1]))
        return

    u = _chord_params(pts)
    ctrl = _generate(pts, u, t1, t2)
    err, split = _max_error(pts, ctrl, u)
    tol2 = tol * tol
    if err <= tol2:
        out.append(ctrl)
        return
    if err <= 16 * tol2:
        for _ in range(MAX_REPARAM_ITERATIONS):
            u = _reparameterize(pts, ctrl, u)
            ctrl = _generate(pts, u, t1, t2)
            err, split = _max_error(pts, ctrl, u)
            if err <= tol2:
                out.append(ctrl)
                return

    tc = _normalize(pts[split - 1] - pts[split + 1])
    if not np.any(tc):
        tc = _normalize(pts[split - 1] - pts[split])
    _fit(pts[: split + 1], t1, tc, tol, out)
    _fit(pts[split:], -tc, t2, tol, out)


def _end_tangents(pts: np.ndarray, closed: bool, k: int = 3):
    n = len(pts)
    k = max(1, min(k, n - 1))
    if closed:
        t = _normalize(pts[k] - pts[-1 - k])
        return t, -t
    return _normalize(pts[k] - pts[0]), _normalize(pts[-1 - k] - pts[-1])


def fit_polyline(pts: np.ndarray, tolerance: float, closed: bool = False) -> list[np.ndarray]:
    """Fit a polyline with cubic Beziers; each segment is a (4, 2) control-point array."""
    pts = dedupe(pts)
    if len(pts) < 2:
        return []
    t1, t2 = _end_tangents(pts, closed)
    out: list[np.ndarray] = []
    _fit(pts, t1, t2, tolerance, out)
    return out


def dedupe(pts: np.ndarray) -> np.ndarray:
    if len(pts) < 2:
        return pts
    keep = np.r_[True, np.any(np.abs(np.diff(pts, axis=0)) > 1e-9, axis=1)]
    return pts[keep]


def smooth(pts: np.ndarray, sigma: float, closed: bool) -> np.ndarray:
    """Gaussian-smooth a polyline to remove pixel staircase noise (open ends stay fixed)."""
    if sigma <= 0 or len(pts) < 5:
        return pts
    r = max(1, int(round(3 * sigma)))
    kernel = np.exp(-0.5 * (np.arange(-r, r + 1) / sigma) ** 2)
    kernel /= kernel.sum()
    if closed:
        body = pts[:-1] if np.allclose(pts[0], pts[-1]) else pts
        padded = np.concatenate([body[-r:], body, body[:r]])
        out = np.column_stack([np.convolve(padded[:, i], kernel, mode="valid") for i in range(2)])
        return np.vstack([out, out[:1]])
    padded = np.concatenate([np.repeat(pts[:1], r, axis=0), pts, np.repeat(pts[-1:], r, axis=0)])
    out = np.column_stack([np.convolve(padded[:, i], kernel, mode="valid") for i in range(2)])
    out[0], out[-1] = pts[0], pts[-1]
    return out


def split_at_corners(pts: np.ndarray, closed: bool, angle_deg: float, k: int = 3):
    """Split a polyline at sharp turns so corners stay sharp after fitting.

    Returns a list of (polyline, closed) pieces.
    """
    n = len(pts)
    body = pts[:-1] if closed and n > 1 and np.allclose(pts[0], pts[-1]) else pts
    m = len(body)
    if angle_deg >= 180 or m < 2 * k + 1:
        return [(pts, closed)]

    idx = np.arange(m)
    if closed:
        prev, nxt = body[(idx - k) % m], body[(idx + k) % m]
        valid = np.ones(m, bool)
    else:
        prev, nxt = body[np.clip(idx - k, 0, m - 1)], body[np.clip(idx + k, 0, m - 1)]
        valid = (idx >= k) & (idx < m - k)
    v1, v2 = body - prev, nxt - body
    cos = np.sum(v1 * v2, axis=1) / (np.linalg.norm(v1, axis=1) * np.linalg.norm(v2, axis=1) + 1e-12)
    angle = np.degrees(np.arccos(np.clip(cos, -1, 1)))
    angle[~valid] = 0

    corners = []
    for i in np.nonzero(angle > angle_deg)[0]:
        window = angle[(np.arange(i - k, i + k + 1) % m)] if closed else angle[max(0, i - k): i + k + 1]
        if angle[i] >= window.max() and (not corners or i - corners[-1] > k):
            corners.append(int(i))
    if not corners:
        return [(pts, closed)]

    if closed:
        start = corners[0]
        ring = np.concatenate([body[start:], body[: start + 1]])
        cuts = [c - start for c in corners] + [m]
        return [(ring[a: b + 1], False) for a, b in zip(cuts[:-1], cuts[1:])]
    cuts = [0] + corners + [m - 1]
    return [(body[a: b + 1], False) for a, b in zip(cuts[:-1], cuts[1:])]

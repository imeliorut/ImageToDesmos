"""Fit polylines with arcs of conic sections.

Every conic arc can be written as a *rational quadratic Bezier*

    P(t) = ((1-t)^2 P0 + 2w t(1-t) P1 + t^2 P2) / ((1-t)^2 + 2w t(1-t) + t^2),   0 <= t <= 1

where the weight w picks the type: w < 1 ellipse, w = 1 parabola, w > 1 hyperbola.
That gives a fitting problem shaped like Schneider's cubic fitter:

* P0 and P2 are the ends of the run of pixels being fitted.
* P1 is where the end tangents (estimated from the data) intersect.
* That leaves one unknown, w. It has a closed-form algebraic least-squares
  solution, which is then polished by minimising the Sampson (first-order
  geometric) distance.
* If the arc still misses some pixel by more than the tolerance, split there
  and recurse. Neighbouring arcs share the tangent at the split, so the
  result is smooth (G1) wherever the image is.

In barycentric coordinates (u, v, s) of the control triangle (P0, P1, P2) the
same arc is the implicit conic  v^2 = 4 w^2 u s, so turning it into a Desmos
equation  Ax^2 + Bxy + Cy^2 + Dx + Ey + F = 0  only needs some algebra (see
``ConicArc.implicit``). The arc is the part of that conic with 0 < v (on P1's
side of the chord) and, for hyperbolas, v < 1 (which excludes the other branch).
"""

from dataclasses import dataclass

import numpy as np

from .curve_fit import _max_deviation_from_chord, _normalize, dedupe

MIN_WEIGHT, MAX_WEIGHT = 1e-3, 1e3
_SAMPLES = 64


@dataclass
class ConicArc:
    """A conic arc as a rational quadratic Bezier. ``p1 is None`` means a straight line."""
    p0: np.ndarray
    p1: np.ndarray | None
    p2: np.ndarray
    w: float = 1.0

    @property
    def is_line(self) -> bool:
        return self.p1 is None

    @property
    def kind(self) -> str:
        if self.is_line:
            return "line"
        if abs(self.w - 1) < 1e-3:
            return "parabola"
        return "ellipse" if self.w < 1 else "hyperbola"

    def sample(self, n: int = _SAMPLES) -> np.ndarray:
        t = np.linspace(0, 1, n)[:, None]
        if self.is_line:
            return (1 - t) * self.p0 + t * self.p2
        b0, b1, b2 = (1 - t) ** 2, 2 * self.w * t * (1 - t), t**2
        return (b0 * self.p0 + b1 * self.p1 + b2 * self.p2) / (b0 + b1 + b2)

    def flip_y(self, height: float) -> "ConicArc":
        f = lambda p: None if p is None else np.array([p[0], height - p[1]])
        return ConicArc(f(self.p0), f(self.p1), f(self.p2), self.w)

    def implicit(self):
        """Implicit form about a local origin ``c``.

        Returns ``(c, (A, B, C, D, E))`` for
            A X^2 + B XY + C Y^2 + D X + E Y = 0,  with X = x - c_x, Y = y - c_y,
        scaled so the largest coefficient is 1.

        ``c`` is the arc's midpoint. It lies on the conic, so there is no constant
        term, and X, Y stay small along the arc. (Expanding about a far-away point,
        such as the control triangle's centroid for a nearly straight arc, makes
        large terms cancel, and rounding the coefficients then visibly moves the curve.)
        """
        c = (self.p0 + 2 * self.w * self.p1 + self.p2) / (2 + 2 * self.w)
        (gu, u0), (gv, v0), (gs, s0) = _barycentric_affine(self.p0 - c, self.p1 - c, self.p2 - c)
        k = 4 * self.w**2
        q = np.outer(gv, gv) - k / 2 * (np.outer(gu, gs) + np.outer(gs, gu))
        lin = 2 * v0 * gv - k * (u0 * gs + s0 * gu)
        coeffs = np.array([q[0, 0], 2 * q[0, 1], q[1, 1], lin[0], lin[1]])
        scale = np.max(np.abs(coeffs))
        if scale > 0:
            coeffs /= scale
        coeffs[np.abs(coeffs) < 1e-9] = 0   # round-off, e.g. B for an axis-aligned ellipse
        return c, coeffs

    def chord_strip(self):
        """Restriction ``0 < n·p + d < h`` selecting just this arc.

        n is the unit normal of the chord P0P2 pointing towards P1, and h is the
        distance from P1 to the chord (only needed for hyperbolas).
        """
        d = self.p2 - self.p0
        n = _normalize(np.array([-d[1], d[0]]))
        if np.dot(n, self.p1 - self.p0) < 0:
            n = -n
        offset = -np.dot(n, self.p0)
        height = float(np.dot(n, self.p1) + offset)
        return n, float(offset), (height if self.w > 1 else None)


def _barycentric_affine(p0, p1, p2):
    """Barycentric coordinates of the triangle as affine functions: [(grad, value_at_origin), ...]."""
    m = np.column_stack([p0 - p2, p1 - p2])
    inv = np.linalg.inv(m)          # (u, v) = inv @ (x - p2)
    gu, gv = inv[0], inv[1]
    u0, v0 = -inv @ p2
    gs, s0 = -(gu + gv), 1 - u0 - v0
    return (gu, u0), (gv, v0), (gs, s0)


def _tangent_intersection(p0, t1, p2, t2):
    """P1 = p0 + a t1 = p2 + b t2. Returns None unless both tangents point forwards."""
    m = np.column_stack([t1, -t2])
    if abs(np.linalg.det(m)) < 1e-6:
        return None
    a, b = np.linalg.solve(m, p2 - p0)
    chord = np.linalg.norm(p2 - p0)
    if a <= 1e-6 or b <= 1e-6 or a > 4 * chord or b > 4 * chord:
        return None
    return p0 + a * t1


def _algebraic_weight(pts, p0, p1, p2) -> float | None:
    """Closed-form least squares for k = 4w^2 in  v^2 = k u s  (a starting guess)."""
    (gu, u0), (gv, v0), (gs, s0) = _barycentric_affine(p0, p1, p2)
    u, v, s = pts @ gu + u0, pts @ gv + v0, pts @ gs + s0
    us = u * s
    denom = np.sum(us * us)
    if denom <= 1e-12:
        return None
    k = np.sum(v * v * us) / denom
    return float(np.sqrt(k) / 2) if k > 0 else None


def _fit_weight(pts, p0, p1, p2) -> tuple[float, np.ndarray]:
    """Weight minimising the RMS geometric distance; returns (w, per-point errors).

    Golden-section search on log(w), bracketed around the algebraic estimate
    when there is one (it can fail when the tangent estimates are a bit off).
    """
    def errors(log_w):
        return _distances_to_polyline(pts, ConicArc(p0, p1, p2, float(np.exp(log_w))).sample(_SAMPLES // 2))

    def cost(log_w):
        return float(np.mean(errors(log_w) ** 2))

    guess = _algebraic_weight(pts, p0, p1, p2)
    if guess is not None:
        lo, hi = np.log(guess) - 1.5, np.log(guess) + 1.5
    else:
        lo, hi = np.log(0.05), np.log(20.0)
    ratio = (np.sqrt(5) - 1) / 2
    a, b = hi - ratio * (hi - lo), lo + ratio * (hi - lo)
    fa, fb = cost(a), cost(b)
    for _ in range(18):
        if fa < fb:
            hi, b, fb = b, a, fa
            a = hi - ratio * (hi - lo)
            fa = cost(a)
        else:
            lo, a, fa = a, b, fb
            b = lo + ratio * (hi - lo)
            fb = cost(b)
    log_w = float(np.clip((lo + hi) / 2, np.log(MIN_WEIGHT), np.log(MAX_WEIGHT)))
    w = float(np.exp(log_w))
    return w, _distances_to_polyline(pts, ConicArc(p0, p1, p2, w).sample())


def _principal_direction(run: np.ndarray, towards: np.ndarray) -> np.ndarray:
    """Unit direction of the best-fit line through ``run``, oriented along ``towards``.

    Much less noisy on pixel data than the difference of two points.
    """
    if len(run) < 2:
        return _normalize(towards)
    axis = np.linalg.svd(run - run.mean(axis=0), full_matrices=False)[2][0]
    return axis if np.dot(axis, towards) >= 0 else -axis


def _end_tangent(pts: np.ndarray, at_start: bool, window: int = 6) -> np.ndarray:
    """Tangent at an end, pointing into the curve (Schneider's convention)."""
    run = pts[: window + 1] if at_start else pts[-1 - window:]
    towards = run[-1] - run[0] if at_start else run[0] - run[-1]
    return _principal_direction(run, towards)


def _center_tangent(pts: np.ndarray, i: int, window: int = 4) -> np.ndarray:
    """Tangent at an interior split point, pointing backwards along the curve."""
    run = pts[max(0, i - window): i + window + 1]
    return _principal_direction(run, pts[max(0, i - window)] - pts[min(len(pts) - 1, i + window)])


def _distances_to_polyline(pts: np.ndarray, poly: np.ndarray) -> np.ndarray:
    a, b = poly[:-1], poly[1:]
    ab = b - a
    t = np.einsum("nmk,mk->nm", pts[:, None, :] - a[None], ab) / (np.sum(ab * ab, axis=1) + 1e-12)
    proj = a[None] + np.clip(t, 0, 1)[..., None] * ab[None]
    return np.min(np.linalg.norm(pts[:, None, :] - proj, axis=2), axis=1)


def _split_index(pts: np.ndarray, errors: np.ndarray | None) -> int:
    n = len(pts)
    if errors is not None:
        i = int(np.argmax(errors[1:-1])) + 1
    else:
        chord = pts[-1] - pts[0]
        if np.linalg.norm(chord) < 1e-9:   # closed loop: split at the far side
            i = int(np.argmax(np.linalg.norm(pts - pts[0], axis=1)))
        else:
            normal = _normalize(np.array([-chord[1], chord[0]]))
            i = int(np.argmax(np.abs((pts - pts[0]) @ normal)))
    return min(max(i, 2), n - 3)


def _fit(pts, t1, t2, tol, out):
    n = len(pts)
    if n < 5 or _max_deviation_from_chord(pts) <= tol:
        out.append(ConicArc(pts[0], None, pts[-1]))
        return

    errors = None
    p1 = _tangent_intersection(pts[0], t1, pts[-1], t2)
    if p1 is not None:
        w, errors = _fit_weight(pts, pts[0], p1, pts[-1])
        if errors.max() <= tol:
            out.append(ConicArc(pts[0], p1, pts[-1], w))
            return

    i = _split_index(pts, errors)
    tc = _center_tangent(pts, i)
    _fit(pts[: i + 1], t1, tc, tol, out)
    _fit(pts[i:], -tc, t2, tol, out)


def fit_conics(pts: np.ndarray, tolerance: float, closed: bool = False) -> list[ConicArc]:
    """Fit a polyline with conic arcs (and straight lines where it is straight)."""
    pts = dedupe(pts)
    if len(pts) < 2:
        return []
    if closed and len(pts) > 8:
        # Tangent across the seam, from points on both sides of it.
        ring = np.vstack([pts[-5:-1], pts[:5]])
        t = _principal_direction(ring, ring[-1] - ring[0])
        t1, t2 = t, -t
    else:
        t1, t2 = _end_tangent(pts, True), _end_tangent(pts, False)
    out: list[ConicArc] = []
    _fit(pts, t1, t2, tolerance, out)
    return out

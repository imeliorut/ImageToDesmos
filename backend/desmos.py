"""Bezier segments -> Desmos LaTeX.

Each cubic is written in power form, x(t) = a t^3 + b t^2 + c t + d, which is
much shorter than the Bernstein form and collapses to a line when a = b = 0.
"""

import numpy as np

# One list holds at most 10,000 elements in Desmos.
MAX_LIST_LENGTH = 10_000

# Variable names for the compact (list) output. Desmos reserves e, so it is skipped.
_X_NAMES = ("a", "b", "c", "d")
_Y_NAMES = ("f", "g", "h", "k")


def power_coefficients(seg: np.ndarray) -> np.ndarray:
    """(4, 2) control points -> (4, 2) coefficients for t^3, t^2, t, 1."""
    p0, p1, p2, p3 = seg
    return np.array([
        p3 - 3 * p2 + 3 * p1 - p0,
        3 * (p2 - 2 * p1 + p0),
        3 * (p1 - p0),
        p0,
    ])


def _num(v: float, decimals: int) -> str:
    s = f"{v:.{decimals}f}".rstrip("0").rstrip(".")
    return "0" if s in ("", "-0") else s


def _polynomial(coeffs, decimals: int) -> str:
    a, b, c, d = (_num(v, decimals) for v in coeffs)
    out = d
    for value, power in ((c, "t"), (b, "t^{2}"), (a, "t^{3}")):
        if value == "0":
            continue
        sign = "-" if value.startswith("-") else "+"
        out += f"{sign}{value.lstrip('-')}{power}"
    return out


def to_expressions(segments: list[np.ndarray], decimals: int = 2) -> list[str]:
    """One parametric expression per segment (easy to edit by hand in Desmos)."""
    out = []
    for seg in segments:
        co = power_coefficients(seg)
        out.append(rf"\left({_polynomial(co[:, 0], decimals)},{_polynomial(co[:, 1], decimals)}\right)")
    return out


def to_list_expressions(segments: list[np.ndarray], decimals: int = 2) -> list[str]:
    """Store coefficients in lists so a single expression draws every segment.

    Desmos renders this far faster than thousands of separate expressions.
    """
    if not segments:
        return []
    coeffs = np.array([power_coefficients(s) for s in segments])   # (n, 4, 2)
    out = []
    for chunk, start in enumerate(range(0, len(segments), MAX_LIST_LENGTH), start=1):
        part = coeffs[start: start + MAX_LIST_LENGTH]
        for axis, names in ((0, _X_NAMES), (1, _Y_NAMES)):
            for power, name in enumerate(names):
                values = ",".join(_num(v, decimals) for v in part[:, power, axis])
                out.append(rf"{name}_{{{chunk}}}=\left[{values}\right]")
        x = "+".join(f"{n}_{{{chunk}}}{p}" for n, p in zip(_X_NAMES, ("t^{3}", "t^{2}", "t", "")))
        y = "+".join(f"{n}_{{{chunk}}}{p}" for n, p in zip(_Y_NAMES, ("t^{3}", "t^{2}", "t", "")))
        out.append(rf"\left({x},{y}\right)")
    return out

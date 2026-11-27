"""Curves -> Desmos LaTeX.

Bezier cubics are written in power form, x(t) = a t^3 + b t^2 + c t + d, which
is much shorter than the Bernstein form and collapses to a line when a = b = 0.

Conic arcs are written as implicit equations about a local centre (h, k),
    A(x-h)^2 + B(x-h)(y-k) + C(y-k)^2 + D(x-h) + E(y-k) = 0,
where (h, k) is the arc's midpoint, restricted to the strip next to the arc's chord so only the arc is drawn.
Straight pieces are written as  ax + by + c = 0, restricted along the line.
"""

import numpy as np

from .conic_fit import ConicArc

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


def _sig(v: float, digits: int) -> str:
    """Round to significant digits, written without exponent notation (Desmos
    would read the e in 1e-05 as Euler's number)."""
    if v == 0 or not np.isfinite(v):
        return "0"
    decimals = max(0, digits - 1 - int(np.floor(np.log10(abs(v)))))
    return _num(v, decimals)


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


# ---------------------------------------------------------------------------
# Conic sections
# ---------------------------------------------------------------------------

# Stand-in upper bound for arcs that only need a one-sided restriction (lists
# need a value for every element).
_NO_LIMIT = 100000

# Compact-form list names for arcs and for straight lines.
_ARC_NAMES = ("a", "b", "c", "d", "f", "h", "k", "p", "q", "r", "m")
_LINE_NAMES = ("s", "u", "v", "w", "z")


def _conic_numbers(arc: ConicArc) -> list[str]:
    """[A, B, C, D, E, h, k, nx, ny, offset, strip_height] as formatted strings.

    A-E use significant digits: long, flat arcs have tiny quadratic terms next to
    large linear ones, and fixed decimals would round them away.
    """
    center, coeffs = arc.implicit()
    normal, offset, height = arc.chord_strip()
    return [
        *(_sig(v, 6) for v in coeffs),
        _num(center[0], 2), _num(center[1], 2),
        _num(normal[0], 5), _num(normal[1], 5), _num(offset, 3),
        _num(height, 3) if height is not None else None,
    ]


def _line_numbers(arc: ConicArc) -> list[str]:
    """[nx, ny, c, lo, hi]: the line nx x + ny y + c = 0, from lo to hi along (-ny, nx)."""
    direction = arc.p2 - arc.p0
    length = np.linalg.norm(direction)
    direction = direction / length if length > 0 else np.array([1.0, 0.0])
    normal = np.array([direction[1], -direction[0]])
    along = sorted((float(-normal[1] * p[0] + normal[0] * p[1]) for p in (arc.p0, arc.p2)))
    return [
        _num(normal[0], 5), _num(normal[1], 5), _num(-float(normal @ arc.p0), 3),
        _num(along[0], 3), _num(along[1], 3),
    ]


def _shifted(var: str, center: str) -> str:
    """'(x-h)' with the sign of h folded in."""
    if center == "0":
        return var
    sign = "+" if center.startswith("-") else "-"
    return rf"\left({var}{sign}{center.lstrip('-')}\right)"


def _sum(terms: list[tuple[str, str]]) -> str:
    """Join coefficient/term pairs like  0.5(x-1)^2 - 2.3(x-1)(y-4) + 7."""
    out = ""
    for value, term in terms:
        if value == "0":
            continue
        sign = "-" if value.startswith("-") else "+"
        magnitude = value.lstrip("-")
        coeff = "" if magnitude == "1" and term else magnitude
        out += f"{sign}{coeff}{term}"
    out = out.lstrip("+")
    return out or "0"


def _linear(nx: str, ny: str, c: str) -> str:
    return _sum([(nx, "x"), (ny, "y"), (c, "")])


def conic_to_latex(arc: ConicArc) -> str:
    if arc.is_line:
        nx, ny, c, lo, hi = _line_numbers(arc)
        along = _sum([(_negate(ny), "x"), (nx, "y")])
        return rf"{_linear(nx, ny, c)}=0\left\{{{lo}\le {along}\le {hi}\right\}}"
    a, b, c, d, e, h, k, nx, ny, off, height = _conic_numbers(arc)
    x, y = _shifted("x", h), _shifted("y", k)
    lhs = _sum([(a, f"{x}^{{2}}"), (b, f"{x}{y}"), (c, f"{y}^{{2}}"), (d, x), (e, y)])
    strip = _linear(nx, ny, off)
    restriction = f"0<{strip}<{height}" if height is not None else f"{strip}>0"
    return rf"{lhs}=0\left\{{{restriction}\right\}}"


def _negate(value: str) -> str:
    if value == "0":
        return value
    return value[1:] if value.startswith("-") else "-" + value


def conics_to_expressions(arcs: list[ConicArc]) -> list[str]:
    """One implicit equation per arc or line."""
    return [conic_to_latex(arc) for arc in arcs]


def conics_to_list_expressions(arcs: list[ConicArc]) -> list[str]:
    """Coefficients in lists: two equations (arcs and lines) draw every piece."""
    out = []
    curved = [a for a in arcs if not a.is_line]
    straight = [a for a in arcs if a.is_line]

    for chunk, start in enumerate(range(0, len(curved), MAX_LIST_LENGTH), start=1):
        rows = [_conic_numbers(a) for a in curved[start: start + MAX_LIST_LENGTH]]
        for i, name in enumerate(_ARC_NAMES):
            values = ",".join(row[i] if row[i] is not None else str(_NO_LIMIT) for row in rows)
            out.append(rf"{name}_{{A{chunk}}}=\left[{values}\right]")
        v = {name: f"{name}_{{A{chunk}}}" for name in _ARC_NAMES}
        x = rf"\left(x-{v['h']}\right)"
        y = rf"\left(y-{v['k']}\right)"
        out.append(
            rf"{v['a']}{x}^{{2}}+{v['b']}{x}{y}+{v['c']}{y}^{{2}}+{v['d']}{x}+{v['f']}{y}=0"
            rf"\left\{{0<{v['p']}x+{v['q']}y+{v['r']}<{v['m']}\right\}}"
        )

    for chunk, start in enumerate(range(0, len(straight), MAX_LIST_LENGTH), start=1):
        rows = [_line_numbers(a) for a in straight[start: start + MAX_LIST_LENGTH]]
        for i, name in enumerate(_LINE_NAMES):
            out.append(rf"{name}_{{L{chunk}}}=\left[{','.join(row[i] for row in rows)}\right]")
        s, u, v, w, z = (f"{n}_{{L{chunk}}}" for n in _LINE_NAMES)
        out.append(rf"{s}x+{u}y+{v}=0\left\{{{w}\le -{u}x+{s}y\le {z}\right\}}")
    return out

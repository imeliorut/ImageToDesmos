"""Image -> curves (cubic Bezier segments or conic arcs).

Three modes decide *which lines* get traced:

* ``edges``      - Canny edge detection, thinned to one-pixel lines and traced
                   along the line. Good for photos.
* ``centerline`` - threshold the dark "ink", thin it, trace the middle of each
                   stroke. Good for drawings, sketches and handwriting.
* ``outline``    - threshold, then trace the outline of every filled shape with
                   potrace. Good for logos, silhouettes and text.

The curve type decides *what they are drawn with*: ``bezier`` (cubic Beziers,
see curve_fit.py) or ``conic`` (arcs of ellipses, parabolas and hyperbolas,
see conic_fit.py).
"""

from dataclasses import dataclass, field, fields
import math
import time

import cv2 as cv
import numpy as np
import potrace

from .conic_fit import ConicArc, fit_conics
from .curve_fit import fit_polyline, line_segment, smooth, split_at_corners
from .skeleton import skeleton_to_polylines

MODES = ("edges", "centerline", "outline")
CURVES = ("bezier", "conic")

# Defaults that differ per mode, applied before user overrides.
MODE_DEFAULTS = {
    "edges": {"blur": 1.0, "tolerance": 1.0, "smoothing": 1.0, "min_length": 10.0},
    "centerline": {"blur": 0.0, "tolerance": 0.8, "smoothing": 1.0, "min_length": 6.0},
    # With Bezier curves, outline mode's tolerance is potrace's curve-optimisation tolerance.
    "outline": {"blur": 0.0, "tolerance": 0.2, "smoothing": 0.0, "min_length": 6.0},
}
# Conic arcs can't bend as freely as cubics, so a little more slack keeps the count down.
CONIC_DEFAULTS = {
    "edges": {"tolerance": 1.2},
    "centerline": {"tolerance": 1.0},
    "outline": {"tolerance": 0.5},
}

# potrace's curve optimisation tolerance when its output is refitted with conics.
_POTRACE_OPTTOLERANCE = 0.2


class InvalidImageError(ValueError):
    pass


@dataclass
class TraceSettings:
    curve: str = "bezier"        # bezier | conic
    mode: str = "edges"          # edges | centerline | outline
    max_size: int = 800          # longest side the image is scaled down to (px)
    blur: float = 1.0            # Gaussian blur sigma before detection, 0 = off
    edge_low: int = 50           # Canny hysteresis thresholds (edges mode)
    edge_high: int = 150
    threshold: int = -1          # ink threshold 0-255, -1 = automatic (Otsu)
    invert: bool = False         # treat light pixels as ink instead of dark ones
    min_length: float = 10.0     # drop curves shorter than this (px)
    tolerance: float = 1.0       # max distance between curve and pixels (px)
    smoothing: float = 1.0       # polyline smoothing sigma before fitting (px)
    corner_angle: float = 60.0   # turns sharper than this stay sharp corners (deg)
    alphamax: float = 1.0        # potrace corner threshold (outline mode)

    _LIMITS = {
        "max_size": (64, 2000),
        "blur": (0, 10),
        "edge_low": (0, 500),
        "edge_high": (0, 500),
        "threshold": (-1, 255),
        "min_length": (0, 500),
        "tolerance": (0.05, 20),
        "smoothing": (0, 5),
        "corner_angle": (0, 180),
        "alphamax": (0, 1.34),
    }

    @classmethod
    def defaults_for(cls, curve: str, mode: str) -> dict:
        out = dict(MODE_DEFAULTS.get(mode, {}))
        if curve == "conic":
            out.update(CONIC_DEFAULTS.get(mode, {}))
        return out

    @classmethod
    def from_dict(cls, data: dict) -> "TraceSettings":
        """Build settings from untrusted input, ignoring unknown keys and clamping ranges."""
        s = cls()
        curve = str(data.get("curve", s.curve))
        mode = str(data.get("mode", s.mode))
        merged = {**cls.defaults_for(curve, mode), **data}
        for f in fields(cls):
            if f.name not in merged:
                continue
            raw = merged[f.name]
            try:
                if f.type in ("bool", bool):
                    value = raw if isinstance(raw, bool) else str(raw).lower() in ("1", "true", "yes", "on")
                elif f.type in ("str", str):
                    value = str(raw)
                elif f.type in ("int", int):
                    value = int(float(raw))
                else:
                    value = float(raw)
            except (TypeError, ValueError):
                raise ValueError(f"Invalid value for {f.name!r}: {raw!r}")
            if isinstance(value, float) and not math.isfinite(value):
                raise ValueError(f"Invalid value for {f.name!r}: {raw!r}")
            if f.name in cls._LIMITS:
                lo, hi = cls._LIMITS[f.name]
                value = type(value)(min(max(value, lo), hi))
            setattr(s, f.name, value)
        if s.mode not in MODES:
            raise ValueError(f"Unknown mode {s.mode!r}; expected one of {', '.join(MODES)}")
        if s.curve not in CURVES:
            raise ValueError(f"Unknown curve type {s.curve!r}; expected one of {', '.join(CURVES)}")
        if s.edge_low > s.edge_high:
            s.edge_low, s.edge_high = s.edge_high, s.edge_low
        return s


@dataclass
class TraceResult:
    width: int
    height: int
    elapsed_ms: float
    # Exactly one of these is filled, depending on the curve type. The y axis points up.
    segments: list[np.ndarray] = field(default_factory=list)   # (4, 2) cubic control points
    conics: list[ConicArc] = field(default_factory=list)

    @property
    def count(self) -> int:
        return len(self.segments) + len(self.conics)


# ---------------------------------------------------------------------------
# Image preparation
# ---------------------------------------------------------------------------

def load_grayscale(data: bytes) -> np.ndarray:
    """Decode an image to 8-bit grayscale, flattening transparency onto white."""
    img = cv.imdecode(np.frombuffer(data, np.uint8), cv.IMREAD_UNCHANGED)
    if img is None:
        raise InvalidImageError("Could not decode image")
    if img.dtype != np.uint8:
        img = cv.convertScaleAbs(img, alpha=255.0 / max(1, int(img.max())))
    if img.ndim == 2:
        return img
    if img.shape[2] == 4:
        alpha = img[:, :, 3:4].astype(np.float32) / 255
        img = (img[:, :, :3].astype(np.float32) * alpha + 255 * (1 - alpha)).astype(np.uint8)
    return cv.cvtColor(img[:, :, :3], cv.COLOR_BGR2GRAY)


def _resize(img: np.ndarray, max_size: int) -> np.ndarray:
    h, w = img.shape
    scale = max_size / max(h, w)
    if scale >= 1:
        return img
    return cv.resize(img, (max(1, round(w * scale)), max(1, round(h * scale))), interpolation=cv.INTER_AREA)


def _ink_mask(img: np.ndarray, s: TraceSettings) -> np.ndarray:
    """Boolean mask of 'ink' pixels (dark by default)."""
    if s.threshold < 0:
        _, binary = cv.threshold(img, 0, 255, cv.THRESH_BINARY + cv.THRESH_OTSU)
    else:
        _, binary = cv.threshold(img, s.threshold, 255, cv.THRESH_BINARY)
    ink = binary == 0
    return ~ink if s.invert else ink


# ---------------------------------------------------------------------------
# Skeleton modes (edges, centerline)
# ---------------------------------------------------------------------------

def _remove_small_components(binary: np.ndarray, min_pixels: float) -> np.ndarray:
    """Drop connected pieces of the skeleton with fewer than ``min_pixels`` pixels.

    Filtering whole pieces (instead of individual strokes) removes specks of
    noise without cutting short branches off larger shapes.
    """
    if min_pixels <= 1:
        return binary
    n, labels, stats, _ = cv.connectedComponentsWithStats(binary, connectivity=8)
    keep = np.zeros(n, bool)
    keep[1:] = stats[1:, cv.CC_STAT_AREA] >= min_pixels
    return np.where(keep[labels], binary, 0).astype(np.uint8)


def _polyline_length(pts: np.ndarray) -> float:
    return float(np.sum(np.linalg.norm(np.diff(pts, axis=0), axis=1)))


def _skeleton_pieces(binary: np.ndarray, s: TraceSettings):
    """Thin a binary image and return smooth pieces (split at corners) ready for fitting."""
    skel = cv.ximgproc.thinning(binary, thinningType=cv.ximgproc.THINNING_GUOHALL)
    skel = _remove_small_components(skel, s.min_length)
    for pts, closed in skeleton_to_polylines(skel):
        if _polyline_length(pts) < 2:
            continue
        for piece, piece_closed in split_at_corners(pts, closed, s.corner_angle):
            yield smooth(piece, s.smoothing, piece_closed), piece_closed


# ---------------------------------------------------------------------------
# Outline mode (potrace)
# ---------------------------------------------------------------------------

def _potrace(ink: np.ndarray, s: TraceSettings, opttolerance: float):
    # potrace traces the pixels that are False in the array it is given.
    return potrace.Bitmap(~ink).trace(
        turdsize=2, alphamax=s.alphamax, opticurve=True, opttolerance=opttolerance
    )


def _potrace_segments(curve) -> list[np.ndarray]:
    """One potrace curve as cubic segments. A potrace corner is two straight lines."""
    start = np.array([curve.start_point.x, curve.start_point.y])
    out = []
    for seg in curve:
        end = np.array([seg.end_point.x, seg.end_point.y])
        if seg.is_corner:
            mid = np.array([seg.c.x, seg.c.y])
            out += [line_segment(start, mid), line_segment(mid, end)]
        else:
            out.append(np.array([start, [seg.c1.x, seg.c1.y], [seg.c2.x, seg.c2.y], end]))
        start = end
    return out


def _sample_cubic(seg: np.ndarray) -> np.ndarray:
    """Points roughly 1 px apart along a cubic (end point excluded)."""
    n = max(2, int(np.ceil(np.sum(np.linalg.norm(np.diff(seg, axis=0), axis=1)))))
    t = np.linspace(0, 1, n, endpoint=False)[:, None]
    return (1 - t) ** 3 * seg[0] + 3 * (1 - t) ** 2 * t * seg[1] + 3 * (1 - t) * t**2 * seg[2] + t**3 * seg[3]


def _potrace_pieces(curve):
    """A potrace curve as dense polylines, split at its corners, for refitting with conics."""
    segments = _potrace_segments(curve)
    is_line = [np.allclose(seg[1], seg[0] + (seg[3] - seg[0]) / 3) for seg in segments]
    # Corners are the joins where a straight piece meets anything; smooth joins aren't cut.
    cut = [i for i in range(len(segments)) if is_line[i] or is_line[i - 1]]
    if not cut:
        pts = np.vstack([_sample_cubic(seg) for seg in segments] + [segments[0][:1]])
        return [(pts, True)]
    pieces = []
    for a, b in zip(cut, cut[1:] + [cut[0] + len(segments)]):
        run = [segments[i % len(segments)] for i in range(a, b)]
        pts = np.vstack([_sample_cubic(seg) for seg in run] + [run[-1][3:4]])
        pieces.append((pts, False))
    return pieces


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def trace_image(data: bytes, settings: TraceSettings) -> TraceResult:
    t0 = time.perf_counter()
    s = settings
    img = _resize(load_grayscale(data), s.max_size)
    if s.blur > 0:
        img = cv.GaussianBlur(img, (0, 0), s.blur)
    h, w = img.shape

    segments: list[np.ndarray] = []
    conics: list[ConicArc] = []

    if s.mode == "outline":
        ink = _ink_mask(img, s)
        opttolerance = s.tolerance if s.curve == "bezier" else _POTRACE_OPTTOLERANCE
        for curve in _potrace(ink, s, opttolerance):
            curve_segments = _potrace_segments(curve)
            if sum(np.linalg.norm(c[3] - c[0]) for c in curve_segments) < s.min_length:
                continue
            if s.curve == "bezier":
                segments += curve_segments
            else:
                for pts, closed in _potrace_pieces(curve):
                    conics += fit_conics(pts, s.tolerance, closed)
    else:
        if s.mode == "edges":
            binary = cv.Canny(img, s.edge_low, s.edge_high, L2gradient=True)
        else:
            binary = _ink_mask(img, s).astype(np.uint8) * 255
        for pts, closed in _skeleton_pieces(binary, s):
            if s.curve == "bezier":
                segments += fit_polyline(pts, s.tolerance, closed)
            else:
                conics += fit_conics(pts, s.tolerance, closed)

    # Image rows grow downwards; Desmos y grows upwards.
    flipped = []
    for seg in segments:
        seg = seg.astype(float).copy()
        seg[:, 1] = h - seg[:, 1]
        flipped.append(seg)
    conics = [arc.flip_y(h) for arc in conics]
    return TraceResult(w, h, (time.perf_counter() - t0) * 1000, segments=flipped, conics=conics)

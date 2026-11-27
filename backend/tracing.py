"""Image -> cubic Bezier segments.

Three modes:

* ``edges``      - Canny edge detection, thinned to one-pixel lines and traced
                   along the line. Good for photos.
* ``centerline`` - threshold the dark "ink", thin it, trace the middle of each
                   stroke. Good for drawings, sketches and handwriting.
* ``outline``    - threshold, then trace the outline of every filled shape with
                   potrace. Good for logos, silhouettes and text.
"""

from dataclasses import dataclass, fields
import math
import time

import cv2 as cv
import numpy as np
import potrace

from .curve_fit import fit_polyline, line_segment, smooth, split_at_corners
from .skeleton import skeleton_to_polylines

MODES = ("edges", "centerline", "outline")

# Per-mode defaults, applied before user overrides.
MODE_DEFAULTS = {
    "edges": {"blur": 1.0, "tolerance": 1.0, "smoothing": 1.0, "min_length": 10.0},
    "centerline": {"blur": 0.0, "tolerance": 0.8, "smoothing": 1.0, "min_length": 6.0},
    # In outline mode tolerance is potrace's curve-optimisation tolerance.
    "outline": {"blur": 0.0, "tolerance": 0.2, "smoothing": 0.0, "min_length": 6.0},
}


class InvalidImageError(ValueError):
    pass


@dataclass
class TraceSettings:
    mode: str = "edges"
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
    def from_dict(cls, data: dict) -> "TraceSettings":
        """Build settings from untrusted input, ignoring unknown keys and clamping ranges."""
        s = cls()
        mode = str(data.get("mode", s.mode))
        merged = {**MODE_DEFAULTS.get(mode, {}), **data}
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
        if s.edge_low > s.edge_high:
            s.edge_low, s.edge_high = s.edge_high, s.edge_low
        return s


@dataclass
class TraceResult:
    segments: list[np.ndarray]   # (4, 2) cubic control points, y axis pointing up
    width: int
    height: int
    elapsed_ms: float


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


def _polyline_length(pts: np.ndarray) -> float:
    return float(np.sum(np.linalg.norm(np.diff(pts, axis=0), axis=1)))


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


def _fit_polylines(polylines, s: TraceSettings) -> list[np.ndarray]:
    segments = []
    for pts, closed in polylines:
        if _polyline_length(pts) < 2:
            continue
        for piece, piece_closed in split_at_corners(pts, closed, s.corner_angle):
            piece = smooth(piece, s.smoothing, piece_closed)
            segments.extend(fit_polyline(piece, s.tolerance, piece_closed))
    return segments


def _trace_skeleton(binary: np.ndarray, s: TraceSettings) -> list[np.ndarray]:
    skel = cv.ximgproc.thinning(binary, thinningType=cv.ximgproc.THINNING_GUOHALL)
    skel = _remove_small_components(skel, s.min_length)
    return _fit_polylines(skeleton_to_polylines(skel), s)


def _trace_outline(ink: np.ndarray, s: TraceSettings) -> list[np.ndarray]:
    # potrace traces the pixels that are False in the array it is given.
    path = potrace.Bitmap(~ink).trace(
        turdsize=2,
        alphamax=s.alphamax,
        opticurve=True,
        opttolerance=s.tolerance,
    )
    segments = []
    for curve in path:
        start = np.array([curve.start_point.x, curve.start_point.y])
        curve_segments = []
        for seg in curve:
            end = np.array([seg.end_point.x, seg.end_point.y])
            if seg.is_corner:
                # A potrace corner is two straight lines meeting at seg.c,
                # not a curve through it.
                mid = np.array([seg.c.x, seg.c.y])
                curve_segments += [line_segment(start, mid), line_segment(mid, end)]
            else:
                curve_segments.append(np.array([start, [seg.c1.x, seg.c1.y], [seg.c2.x, seg.c2.y], end]))
            start = end
        length = sum(np.linalg.norm(c[3] - c[0]) for c in curve_segments)
        if length >= s.min_length:
            segments += curve_segments
    return segments


def trace_image(data: bytes, settings: TraceSettings) -> TraceResult:
    t0 = time.perf_counter()
    s = settings
    img = _resize(load_grayscale(data), s.max_size)
    if s.blur > 0:
        img = cv.GaussianBlur(img, (0, 0), s.blur)

    if s.mode == "edges":
        edges = cv.Canny(img, s.edge_low, s.edge_high, L2gradient=True)
        segments = _trace_skeleton(edges, s)
    elif s.mode == "centerline":
        ink = _ink_mask(img, s).astype(np.uint8) * 255
        segments = _trace_skeleton(ink, s)
    else:
        segments = _trace_outline(_ink_mask(img, s), s)

    h, w = img.shape
    flipped = []
    for seg in segments:
        seg = seg.astype(float).copy()
        seg[:, 1] = h - seg[:, 1]   # image rows grow downwards, Desmos y grows upwards
        flipped.append(seg)
    return TraceResult(flipped, w, h, (time.perf_counter() - t0) * 1000)

"""Turn a one-pixel-wide skeleton image into ordered polylines."""

import cv2 as cv
import numpy as np

# 4-connected neighbours first: walking those before diagonals means the
# corner pixel of an "L" staircase isn't skipped and left behind as a stray path.
_OFFSETS = [(-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (-1, 1), (1, -1), (1, 1)]


def skeleton_to_polylines(skel: np.ndarray) -> list[tuple[np.ndarray, bool]]:
    """Walk a thin binary skeleton and return ``(points, closed)`` pairs.

    ``points`` is an (N, 2) float array of (x, y) pixel coordinates. Strokes
    start at endpoints, branches are walked out of junctions, and whatever is
    left over (pure loops) is walked last. Each stroke is extended by one pixel
    onto an already-visited neighbour so that branches stay joined at
    junctions instead of leaving gaps.
    """
    mask = (skel > 0).astype(np.uint8)
    kernel = np.ones((3, 3), np.float32)
    kernel[1, 1] = 0
    degree_img = cv.filter2D(mask, cv.CV_16S, kernel, borderType=cv.BORDER_CONSTANT)

    ys, xs = np.nonzero(mask)
    pixels = set(zip(ys.tolist(), xs.tolist()))
    degree = {p: int(degree_img[p]) for p in pixels}

    def neighbours(p):
        y, x = p
        for dy, dx in _OFFSETS:
            q = (y + dy, x + dx)
            if q in pixels:
                yield q

    visited: set = set()

    def walk(start):
        path = [start]
        cur = start
        while True:
            nxt = next((q for q in neighbours(cur) if q not in visited), None)
            if nxt is None:
                return path
            visited.add(nxt)
            path.append(nxt)
            cur = nxt

    def attach(path):
        """Join a dead end onto a neighbouring stroke that was already traced."""
        tail = set(path[-4:])
        q = next((q for q in neighbours(path[-1]) if q in visited and q not in tail), None)
        if q is not None:
            path.append(q)
        head = set(path[:4])
        q = next((q for q in neighbours(path[0]) if q in visited and q not in head), None)
        if q is not None:
            path.insert(0, q)
        return path

    results = []

    def emit(path):
        if len(path) < 2:
            return
        closed = len(path) > 3 and max(abs(path[0][0] - path[-1][0]), abs(path[0][1] - path[-1][1])) <= 1
        if not closed:
            path = attach(path)
        if closed and path[0] != path[-1]:
            path.append(path[0])
        pts = np.array([(x, y) for y, x in path], dtype=float)
        results.append((pts, closed))

    endpoints = [p for p, d in degree.items() if d == 1]
    junctions = [p for p, d in degree.items() if d >= 3]
    rest = [p for p, d in degree.items() if d == 2]

    for p in endpoints:
        if p not in visited:
            visited.add(p)
            emit(walk(p))

    for p in junctions:
        visited.add(p)
        for q in list(neighbours(p)):
            if q not in visited:
                visited.add(q)
                emit([p] + walk(q))

    for p in rest:
        if p not in visited:
            visited.add(p)
            forward = walk(p)
            backward = walk(p)
            emit(backward[:0:-1] + forward)

    return results

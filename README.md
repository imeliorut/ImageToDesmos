# Image to Desmos

Upload an image and get it drawn in the [Desmos graphing calculator](https://www.desmos.com/calculator), using either cubic Bezier curves or conic sections (ellipses, parabolas, hyperbolas and lines). The equations can be copied and pasted straight into desmos.com.

**Stack:** Python (Flask, OpenCV, NumPy) backend, React + TypeScript (Vite) frontend.

## Running

Requires Python 3 and Node.js.

```bash
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt   # macOS/Linux: .venv/bin/pip
npm --prefix frontend install
npm --prefix frontend run build
```

Copy `.env.example` to `.env` and fill in `FLASK_SECRET_KEY` and `DESMOS_API_KEY`. Then start the server:

```bash
python backend/app.py
```

Open http://localhost:5000.

---

Inspired by my high school precalc class, where one assignment was to make an image from conic sections.

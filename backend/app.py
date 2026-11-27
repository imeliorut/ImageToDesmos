"""Flask server: JSON tracing API plus the built React frontend."""

import json
import os
from dataclasses import asdict
from pathlib import Path

from dotenv import load_dotenv
from flask import Flask, abort, jsonify, request, send_from_directory
from werkzeug.exceptions import HTTPException

from .desmos import to_expressions, to_list_expressions
from .tracing import MODES, InvalidImageError, TraceSettings, trace_image

load_dotenv()

FRONTEND_DIST = Path(__file__).resolve().parent.parent / "frontend" / "dist"
MAX_UPLOAD_MB = 16


def create_app() -> Flask:
    app = Flask(__name__, static_folder=None)
    app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_MB * 1024 * 1024
    app.secret_key = os.environ["FLASK_SECRET_KEY"]
    desmos_api_key = os.environ["DESMOS_API_KEY"]

    @app.get("/api/config")
    def config():
        return jsonify(
            desmosApiKey=desmos_api_key,
            maxUploadMb=MAX_UPLOAD_MB,
            defaults={mode: asdict(TraceSettings.from_dict({"mode": mode})) for mode in MODES},
        )

    @app.post("/api/trace")
    def trace():
        file = request.files.get("file")
        if file is None or file.filename == "":
            return jsonify(error="No image uploaded"), 400
        try:
            settings = TraceSettings.from_dict(json.loads(request.form.get("settings", "{}")))
        except (json.JSONDecodeError, ValueError) as e:
            return jsonify(error=f"Invalid settings: {e}"), 400

        try:
            result = trace_image(file.read(), settings)
        except InvalidImageError:
            return jsonify(error="Could not read that file as an image"), 400

        return jsonify(
            expressions=to_expressions(result.segments),
            listExpressions=to_list_expressions(result.segments),
            segmentCount=len(result.segments),
            width=result.width,
            height=result.height,
            elapsedMs=round(result.elapsed_ms),
            settings=asdict(settings),
        )

    @app.errorhandler(HTTPException)
    def http_error(e: HTTPException):
        if request.path.startswith("/api/"):
            message = f"Image is larger than {MAX_UPLOAD_MB} MB" if e.code == 413 else e.description
            return jsonify(error=message), e.code
        return e

    @app.get("/", defaults={"path": ""})
    @app.get("/<path:path>")
    def frontend(path: str):
        if path.startswith("api/"):
            abort(404)
        if not (FRONTEND_DIST / "index.html").exists():
            return (
                "Frontend not built. Run `npm run build` in frontend/, "
                "or use the Vite dev server (`npm run dev`).",
                503,
            )
        if path and (FRONTEND_DIST / path).is_file():
            return send_from_directory(FRONTEND_DIST, path)
        return send_from_directory(FRONTEND_DIST, "index.html")

    return app


app = create_app()

if __name__ == "__main__":
    app.run(
        host=os.environ.get("HOST", "127.0.0.1"),
        port=int(os.environ.get("PORT", "5000")),
        debug=os.environ.get("FLASK_DEBUG") == "1",
    )

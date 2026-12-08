import argparse
from datetime import datetime
import hashlib
import hmac
import io
import json
from plataforma import lock as lock_file_handle
import re
import secrets
import sqlite3
import unicodedata
import webbrowser
from contextlib import closing
from pathlib import Path
from threading import Event, Thread

from flask import Flask, abort, redirect, render_template, request, send_file, url_for
from waitress import create_server
from flujo import enable_workflow

from transcripcion import FORMATS, LANGUAGES, MAX_BYTES, MAX_MINUTES, TranscriptionError, transcribe

ROOT = Path(__file__).resolve().parent
STOP_WORDS = set("a al con cual cuando da de del donde el en es la las le lo los me o para por que se un una y".split())


def words(text):
    normalized = unicodedata.normalize("NFKD", text.casefold())
    unaccented = "".join(character for character in normalized if not unicodedata.combining(character))
    return set(re.findall(r"\w+", unaccented)) - STOP_WORDS


def create_app(data_dir, config):
    app = Flask(__name__)
    app.config.update(MAX_CONTENT_LENGTH=MAX_BYTES + 16 * 1024, TRUSTED_HOSTS=["127.0.0.1"])
    app.config["CSRF_TOKEN"] = secrets.token_urlsafe(32)
    preferred_language = config.get("language", "auto")
    if preferred_language not in LANGUAGES:
        preferred_language = "auto"
    database = data_dir / "archivo.sqlite3"
    wake_worker = Event()
    migrations = {
        "imported": "ALTER TABLE recordings ADD COLUMN imported INTEGER",
        "extension": "ALTER TABLE recordings ADD COLUMN extension TEXT NOT NULL DEFAULT '.wav'",
        "language": "ALTER TABLE recordings ADD COLUMN language TEXT NOT NULL DEFAULT 'es'",
        "status": "ALTER TABLE recordings ADD COLUMN status TEXT NOT NULL DEFAULT 'prepared'",
        "error": "ALTER TABLE recordings ADD COLUMN error TEXT NOT NULL DEFAULT ''",
    }

    with closing(sqlite3.connect(database)) as connection, connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS recordings (
                digest TEXT PRIMARY KEY, title TEXT NOT NULL, wav BLOB NOT NULL,
                transcript TEXT NOT NULL, summary TEXT NOT NULL
            )
        """)
        columns = {column[1] for column in connection.execute("PRAGMA table_info(recordings)")}
        for name, migration in migrations.items():
            if name not in columns:
                connection.execute(migration)
        connection.execute("UPDATE recordings SET status = 'queued' WHERE status = 'running'")

    def worker():
        while True:
            with closing(sqlite3.connect(database)) as connection, connection:
                job = connection.execute("""
                    SELECT digest, wav, extension, language FROM recordings
                    WHERE status = 'queued' ORDER BY rowid LIMIT 1
                """).fetchone()
                if job:
                    connection.execute("UPDATE recordings SET status = 'running' WHERE digest = ?", (job[0],))
            if job is None:
                wake_worker.wait(timeout=3)
                wake_worker.clear()
                continue

            digest, audio_bytes, extension, language = job
            transcript, error = "", ""
            try:
                transcript = transcribe(audio_bytes, extension, language,(database,digest))
                status = "done"
            except TranscriptionError as failure:
                status, error = "failed", str(failure)
            except Exception:
                app.logger.exception("Local transcription failed for a queued recording")
                status, error = "failed", "Error de transcripción. Puedes reintentar desde la grabación."

            with closing(sqlite3.connect(database)) as connection, connection:
                connection.execute("""
                    UPDATE recordings SET transcript = ?, status = ?, error = ? WHERE digest = ?
                """, (transcript, status, error, digest))

    def queue_recording(audio_bytes, name, extension, language, captured=None):
        digest = hashlib.sha256(audio_bytes).hexdigest()
        with closing(sqlite3.connect(database)) as connection, connection:
            connection.execute("""
                INSERT INTO recordings (digest, title, wav, transcript, summary, extension, language, status, imported,captured)
                VALUES (?, ?, ?, '', '', ?, ?, 'queued',unixepoch(),?)
                ON CONFLICT(digest) DO UPDATE SET status = 'queued', language = excluded.language
                WHERE recordings.status = 'prepared'
            """, (digest, name, audio_bytes, extension, language,captured))
        wake_worker.set()
        return digest

    def save_recording(audio_bytes, name, extension, language):
        value=request.form.get('captured','')
        try:stamp=int(datetime.fromisoformat(value).timestamp()) if value else None
        except ValueError:abort(400)
        digest = queue_recording(audio_bytes,name,extension,language,stamp)
        return redirect(url_for("index", digest=digest), code=303)

    def find_recording(digest):
        with closing(sqlite3.connect(database)) as connection:
            connection.row_factory = sqlite3.Row
            recording = connection.execute("""
                SELECT digest, title, transcript, summary, status, error, language, extension
                FROM recordings WHERE digest = ?
            """, (digest,)).fetchone()
        if recording is None:
            abort(404)
        return recording

    def render_index(recording=None, **context):
        with closing(sqlite3.connect(database)) as connection:
            connection.row_factory = sqlite3.Row
            recordings = connection.execute("SELECT digest, title, status FROM recordings ORDER BY rowid DESC").fetchall()
        return render_template("index.html", recordings=recordings, recording=recording,
                               languages=LANGUAGES, preferred_language=preferred_language, formats=FORMATS,
                               max_mb=MAX_BYTES // (1024 * 1024), max_minutes=MAX_MINUTES,
                               offer_sample=config.get("offer_sample", True),
                               xiaomi=config.get("source") == "xiaomi", **context)

    @app.before_request
    def validate_form():
        if request.method == "POST" and request.endpoint not in ("pair_mobile","uploaded_mobile"):
            submitted = request.form.get("token", "").encode("utf-8")
            if not hmac.compare_digest(submitted, app.config["CSRF_TOKEN"].encode("ascii")):
                abort(403)

    @app.after_request
    def prevent_external_content(response):
        response.headers["Content-Security-Policy"] = (
            "default-src 'none'; img-src 'self'; style-src 'self'; media-src 'self'; script-src 'self'; connect-src 'self'; "
            "form-action 'self'; frame-ancestors 'none'"
        )
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.errorhandler(413)
    def too_large(_error):
        return render_index(message="El archivo supera el límite de 64 MB."), 413

    @app.get("/", defaults={"digest": None})
    @app.get("/grabaciones/<digest>")
    def index(digest):
        return render_index(find_recording(digest) if digest else None)

    @app.post("/importar")
    def import_recording():
        upload = request.files.get("audio")
        filename = upload.filename.replace("\\", "/").split("/")[-1] if upload and upload.filename else ""
        extension = Path(filename).suffix.lower()
        if extension not in FORMATS:
            return render_index(message="Elige un archivo WAV, M4A, MP3, AAC, FLAC, OGG u OPUS."), 400
        language = request.form.get("language", preferred_language)
        if language not in LANGUAGES:
            return render_index(message="Elige un idioma de la lista."), 400
        data = upload.stream.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            abort(413)
        if not data:
            return render_index(message="El archivo está vacío."), 400
        return save_recording(data, filename[:240], extension, language)

    @app.post("/importar-ejemplo")
    def import_sample():
        return save_recording((ROOT / "ejemplo.wav").read_bytes(), "Llamada de prueba · Taller Luna", ".wav", "es")

    @app.get("/grabaciones/<digest>/estado")
    def status(digest):
        return {"status": find_recording(digest)["status"]}

    @app.post("/grabaciones/<digest>/reintentar")
    def retry(digest):
        language = request.form.get("language", preferred_language)
        if language not in LANGUAGES:
            abort(400)
        with closing(sqlite3.connect(database)) as connection, connection:
            connection.execute("""
                UPDATE recordings SET status = 'queued', error = '', language = ?
                WHERE digest = ? AND status IN ('failed', 'prepared', 'done')
            """, (language, digest))
        wake_worker.set()
        return redirect(url_for("index", digest=digest), code=303)

    @app.get("/grabaciones/<digest>/audio")
    def audio(digest):
        with closing(sqlite3.connect(database)) as connection:
            recording = connection.execute("SELECT wav, extension FROM recordings WHERE digest = ?", (digest,)).fetchone()
        if recording is None:
            abort(404)
        data, extension = recording
        return send_file(io.BytesIO(data), mimetype=FORMATS[extension][1], download_name=f"grabacion{extension}")

    @app.post("/grabaciones/<digest>/consultar")
    def query(digest):
        recording = find_recording(digest)
        question = request.form.get("question", "").strip()[:250]
        terms = words(question)
        lines = recording["transcript"].splitlines()
        scores = [len(words(line) & terms) for line in lines]
        highest = max(scores, default=0)
        matches = [line for line, score in zip(lines, scores) if highest and score == highest]
        return render_index(recording, question=question, matches=matches)

    from semantica import register as semantic_routes
    from voces import register as voice_routes
    semantic_routes(app,database)
    voice_routes(app,database)
    enable_workflow(app, database, queue_recording, find_recording, render_index)
    Thread(target=worker, name="transcripcion-local", daemon=True).start()
    return app


def main():
    parser = argparse.ArgumentParser(description="Abre la web local de Segunda Memoria.")
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--servidor",action="store_true")
    parser.add_argument("--copias",type=Path)
    args = parser.parse_args()
    if args.servidor and not args.copias:
        parser.error("Indica --copias para el servidor.")
    config = json.loads(args.config.read_text(encoding="utf-8"))
    data_dir = Path(config["data_dir"])
    data_dir.mkdir(parents=True, exist_ok=True)
    with (data_dir / "aplicacion.lock").open("a+b") as lock_file:
        try:
            lock_file_handle(lock_file)
        except OSError:
            raise SystemExit("Segunda Memoria ya está abierta con esa carpeta de datos.") from None
        app = create_app(data_dir, config)
        from movil import PORT, valid_host
        mobile_state = args.config.with_name("mobile.json")
        if config.get("mobile") and mobile_state.is_file():
            hostname = json.loads(mobile_state.read_text(encoding="utf-8"))
            if valid_host(hostname):
                app.config["TRUSTED_HOSTS"].append(hostname)
        if args.servidor:
            from servidor import automatic
            automatic(data_dir/"archivo.sqlite3",args.copias.resolve())
        server = create_server(app, host="127.0.0.1", port=PORT if args.servidor or config.get("mobile") else 0, max_request_body_size=MAX_BYTES + 64 * 1024)
        url = f"http://127.0.0.1:{server.effective_port}/"
        print(f"Segunda Memoria disponible en {url}", flush=True)
        print("Puedes cerrar esta ventana para detener la aplicación.", flush=True)
        if not args.no_browser:
            webbrowser.open(url)
        server.run()


if __name__ == "__main__":
    main()

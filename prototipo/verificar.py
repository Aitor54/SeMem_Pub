import ctypes
import hashlib
import json
import os
import queue
import re
import sqlite3
import subprocess
import threading
import wave
import zipfile
from contextlib import closing
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright


def read_shortcut(path, env):
    powershell = Path(env["SYSTEMROOT"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    result = subprocess.run([powershell, "-NoProfile", "-NonInteractive", "-Command", """
        [Console]::OutputEncoding = [System.Text.Encoding]::UTF8
        $link = (New-Object -ComObject WScript.Shell).CreateShortcut($env:SEMEM_TEST_SHORTCUT)
        @{target=$link.TargetPath; arguments=$link.Arguments; directory=$link.WorkingDirectory} | ConvertTo-Json
    """], env=env | {"SEMEM_TEST_SHORTCUT": str(path)}, capture_output=True, encoding="utf-8", check=True)
    return json.loads(result.stdout)


def install_package(extracted, env, interactive):
    if interactive:
        powershell = Path(env["SYSTEMROOT"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        command = [powershell, "-NoProfile", "-STA", "-ExecutionPolicy", "Bypass", "-File",
                   extracted / "Ver-asistente.ps1", "-Install", "-CaptureDirectory", extracted.parent / "capturas"]
    else:
        cmd = Path(env["SYSTEMROOT"]) / "System32/cmd.exe"
        command = [cmd, "/d", "/c", "Instalar.cmd", "--no-launch", "--quiet"]
    result = subprocess.run(command, cwd=extracted, env=env, capture_output=True, timeout=90)
    if result.returncode:
        raise RuntimeError(result.stdout.decode("utf-8", errors="replace") +
                           result.stderr.decode("utf-8", errors="replace"))


def make_m4a(extracted, directory, env):
    payload = extracted / "payload"
    audio = directory / "Llamada de prueba á.m4a"
    script = """
import sys, av
source, target = sys.argv[1:]
with av.open(source) as incoming, av.open(target, 'w', format='mp4') as output:
    stream = output.add_stream('aac', rate=44100)
    stream.layout = 'mono'
    resampler = av.AudioResampler(format='fltp', layout='mono', rate=44100)
    for frame in incoming.decode(audio=0):
        for converted in resampler.resample(frame):
            output.mux(stream.encode(converted))
    for converted in resampler.resample(None):
        output.mux(stream.encode(converted))
    output.mux(stream.encode())
"""
    subprocess.run([payload / "runtime/python.exe", "-B", "-c", script, payload / "ejemplo.wav", audio],
                   env=env, check=True, timeout=30)
    return audio


def start_application(shortcut, env):
    command = subprocess.list2cmdline([shortcut["target"]]) + " " + shortcut["arguments"] + " --no-browser"
    process = subprocess.Popen(command, env=env, cwd=shortcut["directory"], stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT, text=True, errors="replace")
    lines = queue.Queue()

    def consume_output():
        for line in process.stdout:
            lines.put(line)
        lines.put("")

    threading.Thread(target=consume_output, daemon=True).start()
    try:
        for _ in range(10):
            line = lines.get(timeout=10)
            url = re.search(r"http://127\.0\.0\.1:\d+/", line)
            if url:
                return process, url.group()
            if not line:
                break
            print(line.rstrip())
        raise RuntimeError("El acceso directo no arrancó la web local.")
    except Exception:
        stop_application(process)
        raise


def stop_application(process):
    if process.poll() is None:
        subprocess.run(["taskkill.exe","/PID",str(process.pid),"/T","/F"],capture_output=True,timeout=20)
    process.wait(timeout=10)
    process.stdout.close()


def verify_legacy_archive(page, shortcut, env, config_file, recorded_wav):
    legacy_data = config_file.parent / "Datos anteriores"
    legacy_data.mkdir()
    db = legacy_data / "archivo.sqlite3"
    digest = hashlib.sha256(recorded_wav).hexdigest()
    with closing(sqlite3.connect(db)) as database, database:
        database.execute("""
            CREATE TABLE recordings (digest TEXT PRIMARY KEY, title TEXT NOT NULL, wav BLOB NOT NULL,
                                     transcript TEXT NOT NULL, summary TEXT NOT NULL)
        """)
        database.execute("INSERT INTO recordings VALUES (?, ?, ?, ?, ?)",
                         (digest, "Ejemplo de 0.1.0", recorded_wav, "Transcripción anterior", "Resumen anterior"))

    legacy_config = config_file.with_name("legacy.json")
    legacy_config.write_text(json.dumps({"data_dir": str(legacy_data)}), encoding="utf-8")
    legacy_shortcut = shortcut | {"arguments": subprocess.list2cmdline([
        str(Path(shortcut["directory"]) / "app.py"), "--config", str(legacy_config),
    ])}
    process, url = start_application(legacy_shortcut, env)
    try:
        assert page.goto(url + "grabaciones/" + digest).ok
        expect(page.get_by_text("Transcripción anterior", exact=True)).to_be_visible()
        expect(page.get_by_text("Resumen anterior", exact=True)).to_be_visible()
        assert page.request.get(url + "grabaciones/" + digest + "/audio").body() == recorded_wav
        print("La migración desde 0.1.0 conserva audio, transcripción y resumen anteriores")
    finally:
        stop_application(process)


def verify(archive_path):
    assert not ctypes.windll.shell32.IsUserAnAdmin(), "Ejecuta la prueba desde una sesión sin elevar."
    print("Windows IsUserAnAdmin = 0")
    with TemporaryDirectory(prefix="SeMem prueba á ") as temporary:
        isolated = Path(temporary)
        extracted = isolated / "ZIP extraído"
        local = isolated / "AppData Local"
        roaming = isolated / "AppData Roaming"
        env = os.environ | {"LOCALAPPDATA": str(local), "APPDATA": str(roaming),
                            "PATH": str(Path(os.environ["SystemRoot"]) / "System32")}
        config_path = local / "SeMem_Pub/config.json"
        shortcut_path = roaming / "Microsoft/Windows/Start Menu/Programs/Segunda Memoria (prototipo).lnk"
        with zipfile.ZipFile(archive_path) as package:
            assert package.testzip() is None
            assert all(not name.startswith("payload/packages/bin/") for name in package.namelist())
            assert "payload/ejemplo.json" not in package.namelist(), "El guion del ejemplo no debe estar empaquetado."
            assert "payload/engine/msvcp140.dll" in package.namelist()
            package.extractall(extracted)

        install_package(extracted, env, interactive=True)
        shortcut = read_shortcut(shortcut_path, env)
        assert Path(shortcut["target"]).is_relative_to(local / "Programs/SeMem_Pub")
        assert Path(shortcut["target"]).is_file()
        config = json.loads(config_path.read_text(encoding="utf-8"))
        assert {key: config[key] for key in ("language", "offer_sample", "source")} == {
            "language": "es", "offer_sample": True, "source": "xiaomi",
        }
        db = Path(config["data_dir"]) / "archivo.sqlite3"
        assert db.parent == local / "SeMem_Pub/Datos"
        print("Asistente instalado por usuario, sin Python en PATH y con espacios y tildes en las rutas")
        m4a = make_m4a(extracted, isolated, env)

        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel="msedge", headless=True)
            page = browser.new_page(viewport={"width": 400, "height": 800})
            page.route("**/*", lambda route: route.continue_() if route.request.url.startswith("http://127.0.0.1:") else route.abort())
            process, url = start_application(shortcut, env)
            try:
                assert page.goto(url).ok
                expect(page.get_by_role("heading", name="Segunda Memoria")).to_be_visible()
                assert page.request.get(url + "static/estilo.css").ok
                expect(page.get_by_text("Exportar desde Xiaomi")).to_be_visible()
                expect(page.locator("#language")).to_have_value("es")
                page.get_by_label("Archivo de audio").set_input_files(m4a)
                page.get_by_role("button", name="Importar y transcribir").click()
                expect(page.get_by_role("heading", name=m4a.name)).to_be_visible()
                expect(page.locator(".transcript")).to_contain_text(re.compile(r"dos cajas", re.I), timeout=60000)
                expect(page.locator(".transcript")).to_contain_text(re.compile(r"presupuesto", re.I))
                uploaded_url = page.url
                m4a_response = page.request.get(uploaded_url + "/audio")
                assert m4a_response.ok and m4a_response.body() == m4a.read_bytes()
                page.get_by_label("Busca fragmentos de la transcripción").fill("¿Quién llevará las cajas?")
                page.get_by_role("button", name="Buscar").click()
                expect(page.locator("blockquote")).to_contain_text(re.compile(r"dos cajas", re.I))
                page.get_by_label("Archivo de audio").set_input_files({
                    "name": "Mismos bytes.m4a", "mimeType": "audio/mp4", "buffer": m4a.read_bytes(),
                })
                page.get_by_role("button", name="Importar y transcribir").click()
                assert page.url == uploaded_url
                with closing(sqlite3.connect(db)) as database:
                    assert database.execute("SELECT COUNT(*) FROM recordings WHERE status = 'done'").fetchone() == (1,)

                page.get_by_role("button", name="Transcribir grabación ficticia").click()
                expect(page.get_by_role("heading", name="Llamada de prueba · Taller Luna")).to_be_visible()
                expect(page.locator(".transcript")).to_contain_text(re.compile(r"taller", re.I), timeout=60000)
                wav_url = page.url
                audio = page.request.get(wav_url + "/audio")
                assert audio.ok
                with wave.open(BytesIO(audio.body())) as wav:
                    assert wav.getnframes() > wav.getframerate()

                page.get_by_label("Archivo de audio").set_input_files({
                    "name": "Dañado.mp3", "mimeType": "audio/mpeg", "buffer": b"esto no es un MP3",
                })
                page.get_by_role("button", name="Importar y transcribir").click()
                expect(page.get_by_role("alert")).to_contain_text("No se pudo leer el audio", timeout=60000)
                page.get_by_role("button", name="Reintentar").click()
                expect(page.get_by_role("alert")).to_contain_text("No se pudo leer el audio", timeout=60000)
                with closing(sqlite3.connect(db)) as database:
                    assert dict(database.execute("SELECT status, COUNT(*) FROM recordings GROUP BY status")) == {
                        "done": 2, "failed": 1,
                    }
                print("M4A y WAV transcritos con IA local, audio recuperable, búsqueda, deduplicación y error recuperable")
            finally:
                stop_application(process)

            with closing(sqlite3.connect(db)) as database, database:
                database.execute("UPDATE recordings SET status = 'running', transcript = '' WHERE digest = ?",
                                 (wav_url.rsplit("/", 1)[-1],))
            install_package(extracted, env, interactive=False)
            assert json.loads(config_path.read_text(encoding="utf-8")) == config
            assert read_shortcut(shortcut_path, env) == shortcut
            process, url = start_application(shortcut, env)
            try:
                assert page.goto(url + "grabaciones/" + uploaded_url.rsplit("/", 1)[-1]).ok
                expect(page.locator(".transcript")).to_contain_text(re.compile(r"dos cajas", re.I))
                assert page.goto(url + "grabaciones/" + wav_url.rsplit("/", 1)[-1]).ok
                expect(page.locator(".transcript")).to_contain_text(re.compile(r"taller", re.I), timeout=60000)
                print("Reinstalar conserva el archivo y reiniciar retoma los trabajos interrumpidos")
            finally:
                stop_application(process)
            verify_legacy_archive(page, shortcut, env, config_path, (extracted / "payload/ejemplo.wav").read_bytes())
            browser.close()


if __name__ == "__main__":
    verify(Path(__file__).resolve().parents[1] / "dist/SeMem_Pub-0.10.0-Windows-x64.zip")

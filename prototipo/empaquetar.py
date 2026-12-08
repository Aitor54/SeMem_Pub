import hashlib
import json
import os
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory


SOURCE = Path(__file__).resolve().parent
PYTHON_VERSION = "3.13.17"
PYTHON_SHA256 = "9e35319bffedab8b36ad44d8f377cb4f1733bcec257a0b6d04d94f01486ddb38"
WHISPER_BUILD = "b5907"
WHISPER_SHA256 = "ecca07b277d943e9b9f4712856a144b857271a6b333104e511e1988e80db582b"
MODEL_SHA256 = "422f1ae452ade6f30a004d7e5c6a43195e4433bc370bf23fac9cc591f01a8898"
VERSION = "0.10.0"


def download(url, destination, expected_sha256=None):
    with urllib.request.urlopen(url, timeout=90) as response, destination.open("wb") as target:
        shutil.copyfileobj(response, target)
    if expected_sha256:
        with destination.open("rb") as downloaded:
            checksum = hashlib.file_digest(downloaded, "sha256").hexdigest()
        if checksum != expected_sha256:
            raise ValueError(f"La huella de {destination.name} no coincide con la publicada.")


def build_runtime(runtime, temporary):
    archive_path = temporary / "python.zip"
    url = f"https://www.python.org/ftp/python/{PYTHON_VERSION}/python-{PYTHON_VERSION}-embed-amd64.zip"
    download(url, archive_path, PYTHON_SHA256)
    with zipfile.ZipFile(archive_path) as archive:
        archive.extractall(runtime)
    (runtime / "python313._pth").write_text("python313.zip\n.\n..\n..\\packages\n", encoding="ascii")


def build_engine(engine, temporary):
    engine.mkdir()
    archive_path = temporary / "whisper.zip"
    base = "https://github.com/ggml-org/whisper.cpp"
    download(f"{base}/releases/download/{WHISPER_BUILD}/whisper-bin-x64.zip", archive_path, WHISPER_SHA256)
    with zipfile.ZipFile(archive_path) as archive:
        for entry in archive.namelist():
            name = Path(entry).name
            if name in {"whisper-cli.exe", "whisper.dll", "ggml.dll", "ggml-base.dll"} or name.startswith("ggml-cpu-"):
                with archive.open(entry) as source, (engine / name).open("wb") as target:
                    shutil.copyfileobj(source, target)
    download(f"https://raw.githubusercontent.com/ggml-org/whisper.cpp/{WHISPER_BUILD}/LICENSE", engine / "LICENSE-whisper.cpp.txt")
    download("https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-base-q5_1.bin",
             engine / "ggml-base-q5_1.bin", MODEL_SHA256)
    # Deploy the four Microsoft redistributable DLLs beside whisper-cli for per-user installs.
    redistributable = Path(os.environ["SystemRoot"]) / "System32"
    for name in ("msvcp140.dll", "vcomp140.dll", "vcruntime140.dll", "vcruntime140_1.dll"):
        shutil.copyfile(redistributable / name, engine / name)
    subprocess.run([engine / "whisper-cli.exe", "--version"], cwd=engine, check=True)


def synthesize_example(payload):
    powershell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    example = json.loads((SOURCE / "ejemplo.json").read_text(encoding="utf-8"))
    script = """
    $ErrorActionPreference = 'Stop'
    Add-Type -AssemblyName System.Speech
    $speaker = New-Object System.Speech.Synthesis.SpeechSynthesizer
    try {
        $voice = $speaker.GetInstalledVoices() | Where-Object {
            $_.Enabled -and $_.VoiceInfo.Culture.TwoLetterISOLanguageName -eq 'es'
        } | Select-Object -First 1
        if (-not $voice) { throw 'Instala una voz de Windows en español para construir el ejemplo.' }
        $speaker.SelectVoice($voice.VoiceInfo.Name)
        $speaker.SetOutputToWaveFile($env:SEMEM_SAMPLE_PATH)
        $speaker.Speak($env:SEMEM_SAMPLE_TEXT)
    } finally { $speaker.Dispose() }
    """
    env = os.environ | {"SEMEM_SAMPLE_PATH": str(payload / "ejemplo.wav"),
                        "SEMEM_SAMPLE_TEXT": " ".join(example["transcript"])}
    subprocess.run([powershell, "-NoProfile", "-NonInteractive", "-Command", script], env=env, check=True)


def package(output):
    with TemporaryDirectory(prefix="semem-build-") as temporary:
        working = Path(temporary)
        payload = working / "payload"
        payload.mkdir()
        runtime = payload / "runtime"
        wa_zip = working / "whatsapp.zip"
        download("https://github.com/openclaw/wacli/releases/download/v0.27.0/wacli_0.27.0_windows_amd64.zip",
                 wa_zip,"99830875c8958455b2a41300483c6a2fcbe3e867ea579f545f1d3bff92e83c7d")
        with zipfile.ZipFile(wa_zip) as bundle:
            for source, target in (("wacli.exe","wacli.exe"),("LICENSE","LICENSE-wacli.txt")):
                entry = next(name for name in bundle.namelist() if Path(name).name==source)
                with bundle.open(entry) as src, (payload/target).open("wb") as dst:
                    shutil.copyfileobj(src,dst)
        from paquete_modelos import build_models
        build_models(payload,working,download)
        build_runtime(runtime, working)
        build_engine(payload / "engine", working)
        from paquete_texto import build_text_engine
        build_text_engine(payload, working, download)
        subprocess.run([
            sys.executable, "-m", "pip", "--disable-pip-version-check", "install", "--no-compile",
            "--platform", "win_amd64", "--python-version", "3.13", "--only-binary=:all:",
            "--target", str(payload / "packages"), "-r", str(SOURCE / "requirements.txt"),
        ], check=True)
        for name in ("app.py", "fichas.py", "expedientes.py", "notas.py", "revision_externa.py", "novedades_publicas.py", "plataforma.py", "google_tasks.py", "gmail_organizar.py", "transcripcion.py", "flujo.py", "inteligencia.py", "movil.py", "canales.py", "teams.py", "configurar_canales.py", "credencial.py", "semantica.py", "voces.py", "avisos.py", "servidor.py", "ACCESO-MOVIL.txt"):
            shutil.copyfile(SOURCE / name, payload / name)
        for name in ("templates", "static"):
            shutil.copytree(SOURCE / name, payload / name)
        synthesize_example(payload)
        subprocess.run([runtime / "python.exe", "-B", "-c", "import av, flask, sqlite3, waitress"], check=True)

        # The pip launchers bind to the build machine's Python and are unused at runtime.
        pip_launchers = payload / "packages/bin"
        files = sorted(path for path in payload.rglob("*") if path.is_file() and pip_launchers not in path.parents)
        digest = hashlib.sha256()
        for path in files:
            digest.update(path.relative_to(payload).as_posix().encode())
            with path.open("rb") as source_file:
                digest.update(hashlib.file_digest(source_file, "sha256").digest())
        version_file = payload / "version.txt"
        version_file.write_text(f"{VERSION}-{digest.hexdigest()[:12]}\n", encoding="ascii")

        output.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(prefix="semem-zip-", dir=output.parent) as staged:
            zip_path = Path(staged) / output.name
            with zipfile.ZipFile(zip_path, "x", compression=zipfile.ZIP_DEFLATED) as archive:
                for name in ("Instalar.cmd", "instalar.py", "LEEME.txt", "Configurar-Drive.cmd", "configurar_drive.py"):
                    archive.write(SOURCE / name, name)
                archive.write(SOURCE / "ACCESO-MOVIL.txt", "ACCESO-MOVIL.txt")
                archive.write(SOURCE / "TEAMS.txt", "TEAMS.txt")
                archive.write(SOURCE / "Servidor.ps1", "Servidor.ps1")
                archive.write(SOURCE / "SERVIDOR.txt", "SERVIDOR.txt")
                archive.write(SOURCE.parent / "android/README.md", "GUIA-ANDROID.md")
                archive.write(SOURCE.parent / "dist/SeMem-Publica-Android.apk", "SeMem-Publica-Android.apk")
                for name in ("Ver-asistente.ps1", "Asistente.xaml"):
                    archive.write(SOURCE.parent / "asistente" / name, name)
                for path in [*files, version_file]:
                    archive.write(path, path.relative_to(working), compress_type=zipfile.ZIP_STORED if path.suffix==".gguf" else zipfile.ZIP_DEFLATED)
            zip_path.replace(output)
    print(output)


if __name__ == "__main__":
    package(SOURCE.parent / "dist" / f"SeMem_Pub-{VERSION}-Windows-x64.zip")

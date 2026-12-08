import os
import subprocess
import wave
from contextlib import closing
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryFile

import av


FORMATS = {
    ".wav": ("wav", "audio/wav"),
    ".m4a": ("mov", "audio/mp4"),
    ".mp3": ("mp3", "audio/mpeg"),
    ".aac": ("aac", "audio/aac"),
    ".flac": ("flac", "audio/flac"),
    ".ogg": ("ogg", "audio/ogg"),
    ".opus": ("ogg", "audio/ogg"),
}
LANGUAGES = {"es": "Español", "auto": "Detectar automáticamente"}
SAMPLE_RATE = 16000
MAX_MINUTES = 60
MAX_BYTES = 64 * 1024 * 1024
ENGINE = Path(__file__).resolve().with_name("engine")


class TranscriptionError(Exception):
    pass


def normalize_audio(recording, extension, target):
    resampler = av.AudioResampler(format="s16", layout="mono", rate=SAMPLE_RATE)
    sample_count = 0

    def write_frames(writer, frames):
        nonlocal sample_count
        for frame in frames:
            sample_count += frame.samples
            if sample_count > MAX_MINUTES * 60 * SAMPLE_RATE:
                raise TranscriptionError(f"La grabación supera el límite de {MAX_MINUTES} minutos.")
            writer.writeframesraw(bytes(frame.planes[0])[:frame.samples * 2])

    try:
        with av.open(BytesIO(recording) if isinstance(recording,bytes) else recording, format=FORMATS[extension][0], options={"enable_drefs": "0"}) as media:
            if not media.streams.audio:
                raise TranscriptionError("No se encontró una pista de audio.")
            with closing(wave.open(target, "wb")) as writer:
                writer.setparams((1, 2, SAMPLE_RATE, 0, "NONE", "not compressed"))
                for frame in media.decode(audio=0):
                    write_frames(writer, resampler.resample(frame))
                write_frames(writer, resampler.resample(None))
    except (av.error.FFmpegError, ValueError) as error:
        raise TranscriptionError("No se pudo leer el audio. Comprueba el formato y que el archivo se reproduzca.") from error

    if not sample_count:
        raise TranscriptionError("El archivo no contiene audio utilizable.")
    target.seek(0)


def transcribe(recording, extension, language):
    # Use a binary pipe and relative model name so Unicode Windows user paths are kept out of CLI arguments.
    with TemporaryFile(mode="w+b") as normalized:
        normalize_audio(recording, extension, normalized)
        try:
            completed = subprocess.run([
                ENGINE / "whisper-cli.exe", "-m", "ggml-base-q5_1.bin", "-ng", "-sns", "-otxt", "-of", "-",
                "-t", str(min(os.cpu_count() or 1, 4)), "-l", language, "-f", "-",
            ], cwd=ENGINE, stdin=normalized, capture_output=True, check=True, timeout=3600,
                creationflags=subprocess.CREATE_NO_WINDOW)
        except subprocess.TimeoutExpired as error:
            raise TranscriptionError("La transcripción tardó demasiado. Prueba con una grabación más corta.") from error
        except (OSError, subprocess.CalledProcessError) as error:
            raise TranscriptionError("No se pudo ejecutar el modelo local. Reintenta o reinstala el paquete.") from error
    lines = [line.strip() for line in completed.stdout.decode("utf-8-sig", errors="replace").splitlines()]
    transcript = "\n".join(line for line in lines if line)
    if not transcript:
        raise TranscriptionError("El modelo no encontró voz para transcribir.")
    return transcript

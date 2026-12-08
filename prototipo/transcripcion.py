import os
import subprocess
import wave
from contextlib import closing
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryFile, TemporaryDirectory
import json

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


def transcribe(recording, extension, language, checkpoint=None):
    with TemporaryFile(mode="w+b") as normalized:
        normalize_audio(recording, extension, normalized)
        if checkpoint is None:
            return infer(normalized,language)
        import sqlite3
        database,digest=checkpoint
        # The version identifies the ASR model, normalization and chunk duration.
        key=f"whisper-base-q5-v2/180/{language}"
        with closing(sqlite3.connect(database,timeout=30)) as db, wave.open(normalized,'rb') as audio:
            with db:
                db.execute("""CREATE TABLE IF NOT EXISTS asr_chunks(digest TEXT,model TEXT,part INTEGER,text TEXT,
                    PRIMARY KEY(digest,model,part))""")
                db.execute("CREATE TABLE IF NOT EXISTS asr_segments(digest TEXT,model TEXT,part INTEGER,start REAL,end REAL,text TEXT)")
            lines=[]
            for part in range((audio.getnframes()+180*SAMPLE_RATE-1)//(180*SAMPLE_RATE)):
                raw=audio.readframes(180*SAMPLE_RATE)
                cached=db.execute('SELECT text FROM asr_chunks WHERE digest=? AND model=? AND part=?',(digest,key,part)).fetchone()
                if cached:
                    lines.append(cached[0])
                    continue
                with TemporaryFile(mode='w+b') as clip:
                    with wave.open(clip,'wb') as out:
                        out.setparams((1,2,SAMPLE_RATE,0,'NONE','not compressed'))
                        out.writeframes(raw)
                    clip.seek(0)
                    segments=[]
                    text=infer(clip,language,allow_empty=True,segments=segments)
                with db:
                    db.execute('DELETE FROM asr_segments WHERE digest=? AND model=? AND part=?',(digest,key,part))
                    db.executemany('INSERT INTO asr_segments VALUES(?,?,?,?,?,?)',[(digest,key,part,part*180+a,part*180+b,txt) for a,b,txt in segments])
                    db.execute('INSERT OR REPLACE INTO asr_chunks VALUES(?,?,?,?)',(digest,key,part,text))
                lines.append(text)
        result='\n'.join(filter(None,lines))
        if not result:raise TranscriptionError("El modelo no encontró voz para transcribir.")
        return result


def infer(normalized,language,allow_empty=False,segments=None):
    with TemporaryDirectory(prefix='semem-asr-') as tmp:
        return run_whisper(normalized,language,allow_empty,segments,Path(tmp)/'salida')


def run_whisper(normalized,language,allow_empty,segments,output):
    try:
        completed = subprocess.run([
            (ENGINE / "whisper-cli.exe" if os.name=="nt" else "whisper-cli"), "-m", "ggml-base-q5_1.bin", "-ng", "-sns", "-oj", "-of", str(output),
            "-t", str(min(os.cpu_count() or 1, 4)), "-l", language, "-f", "-",
        ], cwd=ENGINE, stdin=normalized, capture_output=True, check=True, timeout=3600,
            creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    except subprocess.TimeoutExpired as error:
        raise TranscriptionError("La transcripción tardó demasiado. Prueba con una grabación más corta.") from error
    except (OSError, subprocess.CalledProcessError) as error:
        raise TranscriptionError("No se pudo ejecutar el modelo local. Reintenta o reinstala el paquete.") from error
    document=json.loads(output.with_suffix('.json').read_text('utf-8-sig'))
    lines=[row['text'].strip() for row in document['transcription']]
    if segments is not None:
        segments.extend((row['offsets']['from']/1000,row['offsets']['to']/1000,row['text'].strip())
                        for row in document['transcription'] if row['text'].strip())
    transcript = "\n".join(line for line in lines if line)
    if not transcript and not allow_empty:
        raise TranscriptionError("El modelo no encontró voz para transcribir.")
    return transcript

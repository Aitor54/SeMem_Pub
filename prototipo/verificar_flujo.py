import ctypes
import os
import re
import shutil
import sqlite3
import subprocess
import time
import zipfile
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright
from verificar import install_package, make_m4a, read_shortcut, start_application, stop_application


def wait_for_rows(database, query, minimum, timeout=180):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        with closing(sqlite3.connect(database)) as connection:
            rows = connection.execute(query).fetchall()
            errors = connection.execute("SELECT error FROM analyses WHERE error<>''").fetchall()
        if errors:
            raise RuntimeError(errors)
        if len(rows) >= minimum:
            return rows
        time.sleep(1)
    raise RuntimeError("Tiempo agotado: " + query)


def verify():
    assert not ctypes.windll.shell32.IsUserAnAdmin()
    root = Path(__file__).resolve().parents[1]
    with TemporaryDirectory(prefix="SeMem flujo á ") as staging:
        staging = Path(staging)
        package = staging / "Paquete"
        roaming = staging / "Roaming"
        local = staging / "Local"
        env = os.environ | {"APPDATA": str(roaming), "LOCALAPPDATA": str(local),
                            "PATH": str(Path(os.environ["SystemRoot"]) / "System32")}
        with zipfile.ZipFile(root / "dist/SeMem_Pub-0.10.0-Windows-x64.zip") as archive:
            archive.extractall(package)
        install_package(package,env,False)
        shortcut = read_shortcut(roaming/"Microsoft/Windows/Start Menu/Programs/Segunda Memoria (prototipo).lnk",env)
        mock = staging/"Drive de prueba"
        inbox = staging/"Entrada"
        inbox.mkdir()
        (mock/"Llamadas").mkdir(parents=True)
        data = local/"SeMem_Pub/Datos"
        (data/"rclone.conf").write_text(f"[semem]\ntype = alias\nremote = {mock}\n",encoding="utf-8")
        audio=make_m4a(package,staging,env)
        db=data/"archivo.sqlite3"
        process,url=start_application(shortcut,env)
        try:
            with sync_playwright() as pw:
                browser=pw.chromium.launch(channel="msedge",headless=True)
                page=browser.new_page(locale="es-ES")
                page.goto(url+"fuentes")
                page.locator("#folder").fill(str(inbox))
                page.locator("#remote").fill("semem:Llamadas")
                page.locator("input[name=startup]").check()
                page.get_by_role("button",name="Guardar fuentes").click()
                assert (roaming/"Microsoft/Windows/Start Menu/Programs/Startup/SeMem_Pub.lnk").is_file()
                shutil.copyfile(audio,inbox/"Taller Luna.m4a")
                query="SELECT digest,summary FROM analyses WHERE error='' AND summary<>''"
                [(digest,summary)]=wait_for_rows(db,query,1)
                print("Resumen:",summary,flush=True)
                assert "120" in summary or "ciento veinte" in summary.lower()
                assert (mock/"Llamadas"/(digest+".m4a")).read_bytes()==audio.read_bytes()
                page.goto(url+"grabaciones/"+digest)
                expect(page.locator("#resumen-local")).to_have_text(summary)
                for question,expected in [("¿De cuánto es el presupuesto?",r"120|ciento veinte"),
                                          ("¿Cuál es el número de teléfono del taller?",r"no consta|no se menciona|no se especifica")]:
                    page.locator("#pregunta").fill(question)
                    page.get_by_role("button",name="Preguntar").click(timeout=120000)
                    expect(page.locator("#respuesta")).to_contain_text(re.compile(expected,re.I),timeout=120000)
                    print(question,page.locator("#respuesta").inner_text(),flush=True)
                initial=wait_for_rows(db,"SELECT id,title FROM tasks",1)
                print("Tareas:",initial,flush=True)
                assert len(initial)==2 and any("presupuesto" in r[1].lower() for r in initial)
                shutil.copyfile(package/"payload/ejemplo.wav",mock/"Llamadas/Otra llamada.wav")
                wait_for_rows(db,query,2)
                linked=wait_for_rows(db,"SELECT task FROM evidence GROUP BY task HAVING count(DISTINCT digest)>1",1)
                assert {r[0] for r in linked} & {r[0] for r in initial}
                update_audio=staging/"Seguimiento.wav"
                script = """
                Add-Type -AssemblyName System.Speech
                $s=New-Object System.Speech.Synthesis.SpeechSynthesizer
                $voice=$s.GetInstalledVoices() | Where-Object { $_.VoiceInfo.Culture.TwoLetterISOLanguageName -eq 'es' } | Select-Object -First 1
                $s.SelectVoice($voice.VoiceInfo.Name)
                $s.SetOutputToWaveFile($env:SEMEM_UPDATE_AUDIO)
                $s.Speak('Clara ya ha enviado por correo el presupuesto de ciento veinte euros. El taller confirma que ha recibido el presupuesto.')
                $s.Dispose()
                """
                subprocess.run([Path(env["SYSTEMROOT"])/"System32/WindowsPowerShell/v1.0/powershell.exe",
                                "-NoProfile","-Command",script],env=env|{"SEMEM_UPDATE_AUDIO":str(update_audio)},check=True)
                shutil.copyfile(update_audio,mock/"Llamadas/Seguimiento.wav")
                wait_for_rows(db,query,3)
                progress=wait_for_rows(db,"SELECT e.task,e.kind,e.quote FROM evidence e JOIN recordings r ON r.digest=e.digest WHERE r.title='Seguimiento.wav' AND kind<>'compromiso'",1,10)
                assert any(task in {r[0] for r in initial if "presupuesto" in r[1].lower()} for task,kind,quote in progress)
                print("Seguimiento:",progress,flush=True)
                page.goto(url+"tareas")
                expect(page.locator("blockquote").first).to_be_visible()
                print("Detección, subida, entrada remota, resumen, preguntas y actualización de tareas verificadas con remoto simulado.")
                browser.close()
        finally:
            stop_application(process)


if __name__=="__main__":
    verify()

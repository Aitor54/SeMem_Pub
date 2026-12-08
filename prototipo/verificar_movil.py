import ctypes
import http.client
import json
import os
import subprocess
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory

from movil import HTTPS, PORT, TARGET, configure
from verificar import read_shortcut, start_application, stop_application


def verify():
    assert not ctypes.windll.shell32.IsUserAnAdmin()
    host = "pc.red-de-prueba.ts.net"
    serve = {}
    commands = []

    def cli(*args):
        commands.append(args)
        if args == ("status", "--json"):
            return json.dumps({"BackendState":"Running", "Self":{"DNSName":host+"."}})
        if args == ("serve", "status", "--json"):
            return json.dumps(serve)
        assert args == ("serve","--bg",f"--https={HTTPS}",TARGET)
        serve.update(TCP={str(HTTPS):{"HTTPS":True}}, Web={f"{host}:{HTTPS}":{"Handlers":{"/":{"Proxy":TARGET}}}})
        return ""

    with TemporaryDirectory(prefix="SeMem movil ") as stage:
        root = Path(stage)
        package = root / "Paquete"
        env = os.environ | {"APPDATA":str(root/"Roaming"), "LOCALAPPDATA":str(root/"Local"),
                            "SEMEM_INSTALL_MOBILE":"1", "SEMEM_INSTALL_SOURCE":"xiaomi",
                            "SEMEM_INSTALL_OFFER_SAMPLE":"1", "SEMEM_INSTALL_LANGUAGE":"es",
                            "SEMEM_INSTALL_DATA_DIR":str(root/"Datos")}
        archive = Path(__file__).resolve().parents[1]/"dist/SeMem_Pub-0.10.0-Windows-x64.zip"
        with zipfile.ZipFile(archive) as z:
            z.extractall(package)
        subprocess.run([package/"payload/runtime/python.exe",package/"instalar.py","--from-wizard","--no-launch"],env=env,check=True)
        config = root/"Local/SeMem_Pub"
        configure(config,cli)
        configure(config,cli)
        assert commands.count(("serve","--bg",f"--https={HTTPS}",TARGET)) == 1
        menu = root/"Roaming/Microsoft/Windows/Start Menu/Programs"
        assert (menu/"SeMem - Configurar acceso móvil.lnk").is_file()
        shortcut = read_shortcut(menu/"Startup/SeMem_Pub.lnk", env)
        for attempt in range(2):
            process,url = start_application(shortcut,env)
            try:
                assert url == TARGET+"/"
                for header,status in [(host,200), ("otro.invalid",400)]:
                    conn=http.client.HTTPConnection("127.0.0.1",PORT,timeout=10)
                    conn.request("GET","/",headers={"Host":header})
                    assert conn.getresponse().status == status
                    conn.close()
            finally:
                stop_application(process)
        print("OK: instalación sin elevar, acceso de inicio, dos arranques locales, Host privado y rechazo de Host ajeno; CLI de Tailscale simulada.")


if __name__ == "__main__":
    verify()

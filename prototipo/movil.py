"""Configuración privada de Serve para esta instalación de Windows."""
import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from tempfile import NamedTemporaryFile

PORT = 18745
HTTPS = 8443
TARGET = f"http://127.0.0.1:{PORT}"


def valid_host(host):
    return bool(re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+)+\.ts\.net", host))


def configure(directory, run, remove=False):
    settings = json.loads((directory / "config.json").read_text(encoding="utf-8"))
    if not remove and not settings.get("mobile"):
        raise ValueError("Activa el acceso móvil en el instalador.")
    state = directory / "mobile.json"
    node = json.loads(run("status", "--json"))
    host = node["Self"]["DNSName"].lower().rstrip(".")
    if node.get("BackendState") != "Running" or not valid_host(host):
        raise ValueError("Conecta el PC a tu red de Tailscale y activa MagicDNS y HTTPS.")
    server = f"{host}:{HTTPS}"
    def endpoint():
        cfg = json.loads(run("serve", "status", "--json") or "{}") or {}
        if (cfg.get("AllowFunnel") or {}).get(server):
            raise ValueError("El puerto está asociado a Funnel. Elige un PC con este puerto libre para acceso privado.")
        tcp = (cfg.get("TCP") or {}).get(str(HTTPS))
        web = (cfg.get("Web") or {}).get(server)
        if not tcp and not web:
            return False
        if not (tcp and tcp.get("HTTPS") and web and web.get("Handlers")=={"/":{"Proxy":TARGET}}):
            raise ValueError("El puerto 8443 ya tiene otra configuración. Se ha conservado.")
        return True
    active = endpoint()
    if remove:
        if active:
            if not state.exists() or json.loads(state.read_text()) != host:
                raise ValueError("Este asistente no reconoce el endpoint como propio.")
            run("serve",f"--https={HTTPS}","off")
        state.unlink(missing_ok=True)
        return "Acceso móvil retirado."
    if not active:
        run("serve","--bg",f"--https={HTTPS}",TARGET)
        if not endpoint():
            raise ValueError("Serve aún no ha confirmado el destino. Revisa la autorización HTTPS.")
    with NamedTemporaryFile(mode="w",dir=directory,delete=False,encoding="ascii") as tmp:
        json.dump(host,tmp)
    Path(tmp.name).replace(state)
    return f"En el Xiaomi abre https://{server}/ . Si Segunda Memoria estaba abierta, ciérrala y vuelve a abrirla."


def main():
    print("PC: instala Tailscale desde https://tailscale.com/download/windows e inicia sesión en tu propia red.")
    print("Xiaomi: instala Tailscale desde Google Play, inicia sesión en esa red y acepta la conexión VPN.")
    print("La guía ACCESO-MOVIL.txt incluye los permisos, el arranque y la prueba con datos móviles.")
    operation = input("1. Activar o comprobar acceso privado   2. Retirar acceso   Intro. Salir\n> ").strip()
    if operation not in {"1","2"}:
        return
    cli = shutil.which("tailscale.exe") or str(Path(os.environ["ProgramFiles"])/"Tailscale/tailscale.exe")
    def run(*args):
        return subprocess.check_output([cli,*args],text=True,encoding="utf-8",timeout=120)
    try:
        print(configure(Path(os.environ["LOCALAPPDATA"])/"SeMem_Pub",run,operation=="2"))
    except (OSError,ValueError,KeyError,subprocess.SubprocessError) as error:
        print("No se pudo completar la configuración:",error)
    input("Pulsa Intro para cerrar.")

if __name__=="__main__":
    main()

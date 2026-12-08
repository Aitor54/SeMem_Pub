import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory


def create_shortcut(shortcut, target, arguments, working_dir):
    env = os.environ | {
        "SEMEM_SHORTCUT": str(shortcut),
        "SEMEM_TARGET": str(target),
        "SEMEM_ARGUMENTS": subprocess.list2cmdline(arguments),
        "SEMEM_WORKING_DIR": str(working_dir),
    }
    powershell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    script = """
    $ErrorActionPreference = 'Stop'
    $shell = New-Object -ComObject WScript.Shell
    $link = $shell.CreateShortcut($env:SEMEM_SHORTCUT)
    $link.TargetPath = $env:SEMEM_TARGET
    $link.Arguments = $env:SEMEM_ARGUMENTS
    $link.WorkingDirectory = $env:SEMEM_WORKING_DIR
    $link.Description = 'Abrir Segunda Memoria'
    $link.Save()
    """
    subprocess.run([powershell, "-NoProfile", "-NonInteractive", "-Command", script], env=env, check=True)


def install(args):
    payload = Path(__file__).resolve().with_name("payload")
    package_id = (payload / "version.txt").read_text(encoding="ascii").strip()
    if not re.fullmatch(r"\d+\.\d+\.\d+-[a-f0-9]{12}", package_id):
        raise ValueError("El identificador del paquete no es válido.")

    app_root = Path(os.environ["LOCALAPPDATA"]) / "Programs/SeMem_Pub"
    shortcut_dir = Path(os.environ["APPDATA"]) / "Microsoft/Windows/Start Menu/Programs"
    config_dir = Path(os.environ["LOCALAPPDATA"]) / "SeMem_Pub"
    config_file = config_dir / "config.json"
    default_data = config_dir / "Datos"
    settings = {"language": "auto", "source": "manual", "offer_sample": True}
    if config_file.exists():
        settings.update(json.loads(config_file.read_text(encoding="utf-8")))
        default_data = Path(settings["data_dir"])

    answer = args.data_dir
    if args.from_wizard:
        answer = os.environ.get("SEMEM_INSTALL_DATA_DIR")
        settings.update(mobile=os.environ.get("SEMEM_INSTALL_MOBILE") == "1", language=os.environ["SEMEM_INSTALL_LANGUAGE"], source=os.environ["SEMEM_INSTALL_SOURCE"],
                        offer_sample=os.environ["SEMEM_INSTALL_OFFER_SAMPLE"] == "1")
    if settings["language"] not in {"auto", "es"} or settings["source"] not in {"manual", "xiaomi"}:
        raise ValueError("El instalador recibió opciones de idioma u origen no válidas.")
    if not args.quiet and not answer:
        print("Segunda Memoria · Instalación para el usuario actual")
        print("Este prototipo incluye una grabación ficticia para probar la web.")
        answer = input(f"Carpeta de datos [{default_data}]: ").strip().strip('"')
    data_dir = Path(answer).expanduser().resolve() if answer else default_data
    if data_dir == app_root or app_root in data_dir.parents:
        raise ValueError("Elige una carpeta de datos fuera de la carpeta de la aplicación.")

    data_dir.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="semem-write-", dir=data_dir):
        pass
    app_root.mkdir(parents=True, exist_ok=True)
    release_dir = app_root / package_id
    if not release_dir.exists():
        with TemporaryDirectory(prefix="installation-", dir=app_root) as staging:
            staged = Path(staging) / "payload"
            shutil.copytree(payload, staged)
            try:
                staged.rename(release_dir)
            except FileExistsError:
                # Another installer finished publishing this same version.
                pass

    shortcut_dir.mkdir(parents=True, exist_ok=True)
    shortcut = shortcut_dir / "Segunda Memoria (prototipo).lnk"
    runtime = release_dir / "runtime/python.exe"
    launch_args = [str(release_dir / "app.py"), "--config", str(config_file)]
    config_dir.mkdir(parents=True, exist_ok=True)
    config = json.dumps(settings | {"data_dir": str(data_dir)}, ensure_ascii=False, indent=2) + "\n"
    if not config_file.exists() or config_file.read_text(encoding="utf-8") != config:
        with TemporaryDirectory(prefix="config-", dir=config_dir) as staging:
            staged_config = Path(staging) / "config.json"
            staged_config.write_text(config, encoding="utf-8")
            staged_config.replace(config_file)
    create_shortcut(shortcut, runtime, launch_args, release_dir)
    create_shortcut(shortcut_dir / "SeMem - Configurar canales.lnk", runtime,
                    ["-X", "utf8", str(release_dir / "configurar_canales.py")], release_dir)
    (shortcut_dir / "SeMem - Configurar correo y WhatsApp.lnk").unlink(missing_ok=True)
    startup = shortcut_dir / "Startup/SeMem_Pub.lnk"
    mobile_link = shortcut_dir / "SeMem - Configurar acceso móvil.lnk"
    if settings.get("mobile"):
        create_shortcut(mobile_link, runtime, [str(release_dir / "movil.py")], release_dir)
        startup.parent.mkdir(parents=True, exist_ok=True)
    if startup.exists() or settings.get("mobile"):
        shutil.copyfile(shortcut,startup)

    print(f"Aplicación instalada en {release_dir}")
    print(f"Datos en {data_dir}")
    print(f"Acceso directo en {shortcut}")
    if not args.no_launch:
        subprocess.Popen([runtime, *launch_args], cwd=release_dir, creationflags=subprocess.CREATE_NEW_CONSOLE)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Instala el prototipo para el usuario actual.")
    parser.add_argument("--data-dir", help="Carpeta de datos")
    parser.add_argument("--quiet", action="store_true", help="Usa los valores indicados o predeterminados")
    parser.add_argument("--no-launch", action="store_true", help="Termina sin abrir la aplicación")
    parser.add_argument("--from-wizard", action="store_true", help=argparse.SUPPRESS)
    try:
        install(parser.parse_args())
    except (OSError, ValueError, subprocess.SubprocessError, KeyError) as error:
        print(f"Error de instalación. {error}", file=sys.stderr)
        raise SystemExit(1) from None

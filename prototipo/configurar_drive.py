import json
import os
import subprocess
from pathlib import Path

config = Path(os.environ["LOCALAPPDATA"]) / "SeMem_Pub/config.json"
if not config.is_file():
    raise SystemExit("Instala primero Segunda Memoria para este usuario.")
data = Path(json.loads(config.read_text(encoding="utf-8"))["data_dir"])
print("Crea una conexión Google Drive llamada semem para esta instalación.")
raise SystemExit(subprocess.call([Path(__file__).with_name("payload") / "rclone.exe", "--config", data / "rclone.conf", "config"]))

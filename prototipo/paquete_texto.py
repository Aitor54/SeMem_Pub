import hashlib
import os
import shutil
import zipfile
from pathlib import Path

MODEL_SHA = "6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e"
ENGINE_SHA = "858d8005cd941ff672af5d028ce9e41ee019e639c66e9939a00df0822f7c1437"


def build_text_engine(payload, working, download):
    engine = payload / "texto"
    engine.mkdir()
    model = engine / "qwen.gguf"
    cached = os.environ.get("SEMEM_BUILD_GGUF")
    if cached:
        with open(cached,"rb") as source:
            if hashlib.file_digest(source,"sha256").hexdigest()!=MODEL_SHA:
                raise ValueError("Modelo de texto incorrecto")
        shutil.copyfile(cached,model)
    else:
        download("https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/resolve/main/qwen2.5-1.5b-instruct-q4_k_m.gguf",model,MODEL_SHA)
    archive=working/"llama.zip"
    download("https://github.com/ggml-org/llama.cpp/releases/download/b13072/llama-b13072-bin-win-cpu-x64.zip",archive,ENGINE_SHA)
    with zipfile.ZipFile(archive) as bundle:
        for name in bundle.namelist():
            if "/" not in name and (name in {"llama-completion.exe","llama-completion-impl.dll","llama-common.dll","llama.dll","libomp.dll","LICENSE-LLVM-OpenMP"} or name.startswith("ggml") and name.endswith(".dll")):
                bundle.extract(name,engine)
    for dependency in ("msvcp140.dll","vcomp140.dll","vcruntime140.dll","vcruntime140_1.dll"):
        shutil.copyfile(payload/"engine"/dependency,engine/dependency)
    download("https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/resolve/main/LICENSE",engine/"LICENSE-Qwen.txt")
    download("https://raw.githubusercontent.com/ggml-org/llama.cpp/b13072/LICENSE",engine/"LICENSE-llama.txt")
    executable=shutil.which("rclone.exe")
    if not executable:
        raise RuntimeError("Instala rclone en el equipo de compilación.")
    shutil.copyfile(executable,payload/"rclone.exe")

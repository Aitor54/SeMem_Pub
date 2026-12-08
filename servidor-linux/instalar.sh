#!/usr/bin/env bash
# Instalación aislada por usuario. El prefijo debe ser una carpeta nueva.
set -euo pipefail
umask 077
prefix=${1:?Indica un directorio de instalación nuevo mediante una ruta absoluta}
archive=${2:?Indica el ZIP público 0.7.0 con los modelos}
[[ "$prefix" == /* && ! -e "$prefix" ]]
echo "abc39a0aa18325f44593376a5076b53ed98571127d56138aba9435a9bb1adfd2  $archive" | sha256sum --check --status
src=$(cd "$(dirname "$0")/../prototipo" && pwd)
mkdir -p "$prefix/bin" "$prefix/app" "$prefix/build"
cp "$src"/*.py "$prefix/app/"
cp -r "$src/templates" "$src/static" "$prefix/app/"
python3 -m venv "$prefix/venv"
"$prefix/venv/bin/pip" install -r "$src/requirements.txt"
python3 - "$archive" "$prefix/app" <<'PY'
import sys,zipfile
from pathlib import Path
with zipfile.ZipFile(sys.argv[1]) as z:
    for name in z.namelist():
        if name.startswith('payload/modelos/') or name in ('payload/engine/ggml-base-q5_1.bin','payload/texto/qwen.gguf','payload/ejemplo.wav'):
            dest=Path(sys.argv[2])/name.removeprefix('payload/')
            dest.parent.mkdir(parents=True,exist_ok=True)
            with dest.open('wb') as out,z.open(name) as src:
                import shutil
                shutil.copyfileobj(src,out)
PY
build_engine(){
    local project=$1 commit=$2 target=$3
    shift 3
    local dir="$prefix/build/$project"
    git init -q "$dir"
    git -C "$dir" fetch -q --depth=1 "https://github.com/ggml-org/$project.git" "$commit"
    git -C "$dir" checkout -q --detach FETCH_HEAD
    cmake -S "$dir" -B "$dir/out" -DCMAKE_BUILD_TYPE=Release -DBUILD_SHARED_LIBS=OFF -DGGML_NATIVE=OFF "$@"
    cmake --build "$dir/out" --target "$target" --parallel "${SEMEM_JOBS:-2}"
    cp "$dir/out/bin/$target" "$prefix/bin/"
}
build_engine whisper.cpp 5eaee0cc9024eb9e9a99469199920c8b7f5cb9ec whisper-cli -DWHISPER_BUILD_TESTS=OFF
build_engine llama.cpp ad10e73c02be55c30a95a0ba1e71709fb47721ec llama-completion -DLLAMA_BUILD_TESTS=OFF -DLLAMA_BUILD_TOOLS=ON -DLLAMA_BUILD_EXAMPLES=ON -DLLAMA_BUILD_SERVER=OFF
case "$(uname -m)" in
 aarch64) arch=arm64; checksum=09de1740d88423f0d9efee61511b12b36416597da427edb8e0c77b1b3cf8b590;;
 x86_64) arch=amd64; checksum=5ef2b0553c590454acc233fb0cfcd58fb712ece4ed33186ae341d69db877302c;;
 *) exit 2;;
esac
curl -fsSL "https://github.com/openclaw/wacli/releases/download/v0.27.0/wacli_0.27.0_linux_${arch}.tar.gz" -o "$prefix/build/wacli.tar.gz"
echo "$checksum  $prefix/build/wacli.tar.gz" | sha256sum --check --status
tar -xOf "$prefix/build/wacli.tar.gz" ./wacli > "$prefix/bin/wacli"
chmod 700 "$prefix/bin/wacli"
cat > "$prefix/iniciar" <<'SH'
#!/usr/bin/env bash
set -eu
umask 077
base=$(cd "$(dirname "$0")" && pwd)
export PATH="$base/bin:$PATH"
config="${XDG_CONFIG_HOME:-$HOME/.config}/SeMem_Pub/config.json"
"$base/venv/bin/python" - "$config" <<'PY'
import json,sys,os
from pathlib import Path
p=Path(sys.argv[1])
p.parent.mkdir(parents=True,exist_ok=True)
if not p.exists():
    with p.open('x') as out:json.dump({'data_dir':str(Path(os.getenv('XDG_DATA_HOME',Path.home()/'.local/share'))/'SeMem_Pub'),'language':'auto'},out)
PY
exec "$base/venv/bin/python" "$base/app/app.py" --config "$config" --servidor --no-browser --copias "${1:?Indica el directorio de copias}"
SH
chmod 700 "$prefix/iniciar"

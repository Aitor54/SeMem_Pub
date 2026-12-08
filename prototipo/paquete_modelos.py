"""Incluye modelos públicos verificados en el paquete sin conexiones en ejecución."""
import hashlib
import os
import shutil
import tarfile
from pathlib import Path

E5 = 'https://huggingface.co/Xenova/multilingual-e5-small/resolve/761b726dd34fb83930e26aab4e9ac3899aa1fa78/'
SHERPA = 'https://github.com/k2-fsa/sherpa-onnx/releases/download/'
VOCAB_SHA256 = '0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39'
FILES = [
    ('e5.onnx',E5+'onnx/model_quantized.onnx','f80102d3f2a1229f387d3c81909990d8945513e347b0eab049f7de3c6f98c193'),
    ('tokenizer.json',E5+'tokenizer.json',VOCAB_SHA256),
    ('voz.onnx',SHERPA+'speaker-recongition-models/3dspeaker_speech_campplus_sv_en_voxceleb_16k.onnx','98daf9bcf1c8abf3db374fec4c27a5eda7c58705bb3f180d057b085a72a88bb5'),
]
SEG = 'sherpa-onnx-pyannote-segmentation-3-0'


def build_models(payload, working, download):
    models = payload/'modelos'
    models.mkdir()
    cache = os.getenv('SEMEM_MODEL_CACHE')
    for name,url,sha in FILES+[(SEG+'.tar.bz2',SHERPA+'speaker-segmentation-models/'+SEG+'.tar.bz2',
                                '24615ee884c897d9d2ba09bb4d30da6bb1b15e685065962db5b02e76e4996488')]:
        target = (working if name.endswith('.bz2') else models)/name
        if cache and (Path(cache)/name).is_file():
            with (Path(cache)/name).open('rb') as file:
                if hashlib.file_digest(file,'sha256').hexdigest()!=sha:
                    raise ValueError('Modelo incorrecto: '+name)
            shutil.copyfile(Path(cache)/name,target)
        else:
            download(url,target,sha)
    with tarfile.open(working/(SEG+'.tar.bz2')) as tar:
        for member,out in [('model.onnx','segmentar.onnx'),('LICENSE','LICENSE-pyannote.txt')]:
            with tar.extractfile(SEG+'/'+member) as source, (models/out).open('wb') as dest:
                shutil.copyfileobj(source,dest)
    download('https://raw.githubusercontent.com/modelscope/3D-Speaker/main/LICENSE',models/'LICENSE-3D-Speaker.txt')
    download('https://raw.githubusercontent.com/microsoft/unilm/master/LICENSE',models/'LICENSE-E5.txt')

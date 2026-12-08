"""Contraseñas IMAP protegidas con DPAPI para el usuario actual de Windows."""
import ctypes
import os
from ctypes import wintypes
from pathlib import Path
from tempfile import NamedTemporaryFile


class Blob(ctypes.Structure):
    _fields_ = [('size',wintypes.DWORD),('data',ctypes.POINTER(ctypes.c_ubyte))]


def transform(data, encrypt):
    buffer = (ctypes.c_ubyte * len(data)).from_buffer_copy(data)
    source = Blob(len(data),buffer)
    dest = Blob()
    crypt = ctypes.WinDLL('crypt32',use_last_error=True)
    function = crypt.CryptProtectData if encrypt else crypt.CryptUnprotectData
    if not function(ctypes.byref(source),None,None,None,None,1,ctypes.byref(dest)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return ctypes.string_at(dest.data,dest.size)
    finally:
        ctypes.windll.kernel32.LocalFree(ctypes.cast(dest.data,ctypes.c_void_p))


def location(account):
    from plataforma import config_path
    return config_path().parent/'credenciales'/account


def store_password(account, password):
    path = location(account)
    path.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    with NamedTemporaryFile(dir=path.parent,delete=False) as file:
        file.write(transform(password.encode(),True) if os.name=="nt" else password.encode())
    Path(file.name).replace(path)


def password_for(account):
    data=location(account).read_bytes()
    return (transform(data,False) if os.name=="nt" else data).decode()

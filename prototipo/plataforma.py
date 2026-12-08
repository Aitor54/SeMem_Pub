import os
from pathlib import Path


def config_path():
    root=Path(os.environ['LOCALAPPDATA']) if os.name=='nt' else Path(os.environ.get('XDG_CONFIG_HOME',Path.home()/'.config'))
    return root/'SeMem_Pub/config.json'


def lock(handle):
    if os.name=='nt':
        import msvcrt
        handle.seek(0)
        msvcrt.locking(handle.fileno(),msvcrt.LK_NBLCK,1)
    else:
        import fcntl
        fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)

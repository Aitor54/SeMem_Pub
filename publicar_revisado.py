"""Cola local de commits técnicos revisados para el repositorio público."""
import argparse
import re
import subprocess
from pathlib import Path

REMOTE='https://github.com/Aitor54/SeMem_Pub.git'


def git(*args):
    return subprocess.check_output(['git',*args],text=True).strip()


def check(commit,base):
    if not re.fullmatch('[a-f0-9]{40}',commit) or git('rev-parse',commit+'^')!=base:
        raise ValueError('Revisa un único commit sobre el main público vigente.')
    if len(git('rev-list','--parents','-n1',commit).split())!=2:raise ValueError('Revisa un commit sin fusiones.')
    paths=git('diff','--name-only','--no-renames',base,commit).splitlines()
    for name in paths:
        path=Path(name)
        if path.suffix.lower() not in {'.py','.java','.md','.txt','.xml','.html','.css','.js','.ps1','.sh','.service','.cmd','.yml','.xaml','.svg'}:
            raise ValueError('La cola admite únicamente código y documentación revisados.')
    subprocess.run(['gitleaks','git','--log-opts='+base+'..'+commit,'--redact','--no-banner','.'],check=True)


def run(approved):
    root=Path(git('rev-parse','--absolute-git-dir'))
    queue=root/'semem-publicacion'
    if approved:
        base=git('ls-remote',REMOTE,'refs/heads/main').split()[0]
        check(approved,base)
        with queue.open('x',encoding='ascii') as out:out.write(approved)
    elif queue.exists():
        commit=queue.read_text('ascii').strip()
        base=git('ls-remote',REMOTE,'refs/heads/main').split()[0]
        if commit!=base:
            check(commit,base)
            subprocess.run(['git','push',REMOTE,commit+':refs/heads/main'],check=True)
        if queue.read_text('ascii').strip()==commit:queue.unlink(missing_ok=True)


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--aprobar-commit',help='SHA completo que has revisado para publicación pública')
    run(p.parse_args().aprobar_commit)

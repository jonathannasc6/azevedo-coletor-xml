"""Impede duas rodadas ao mesmo tempo (tarefa de hora em hora + instalador, por exemplo)."""
from __future__ import annotations

import sys


class Ocupado(RuntimeError):
    pass


class Trava:
    def __init__(self, caminho):
        self.caminho = str(caminho)
        self.f = None

    def __enter__(self):
        self.f = open(self.caminho, "a+b")
        try:
            if sys.platform == "win32":
                import msvcrt
                self.f.seek(0)
                msvcrt.locking(self.f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self.f.close()
            raise Ocupado("o coletor já está rodando") from None
        return self

    def __exit__(self, *exc):
        try:
            if sys.platform == "win32":
                import msvcrt
                self.f.seek(0)
                msvcrt.locking(self.f.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.f.fileno(), fcntl.LOCK_UN)
        except OSError:
            pass
        self.f.close()
        return False

"""Onde ficam as coisas no computador do cliente.

C:\\Program Files\\AzevedoColetor\\          python\\ e iniciar.py (instalados; não mudam com as atualizações)
C:\\ProgramData\\AzevedoColetor\\app\\       uma pasta por versão do coletor + atual.txt / anterior.txt
C:\\ProgramData\\AzevedoColetor\\dados\\     config.json, senha.bin (cifrada), estado.db, coletor.log
C:\\ProgramData\\AzevedoColetor\\situacao\\  situacao.html (a única pasta que o usuário comum pode ler)
"""
from __future__ import annotations

import os
from pathlib import Path


def base() -> Path:
    v = os.environ.get("AZCOL_BASE")          # usado nos testes
    if v:
        return Path(v)
    return Path(os.environ.get("PROGRAMDATA") or r"C:\ProgramData") / "AzevedoColetor"


def _pasta(nome: str) -> Path:
    p = base() / nome
    p.mkdir(parents=True, exist_ok=True)
    return p


def dados() -> Path:
    return _pasta("dados")


def app() -> Path:
    return _pasta("app")


def situacao() -> Path:
    return _pasta("situacao")

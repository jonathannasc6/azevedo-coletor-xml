"""Cifra a senha de app do e-mail com a DPAPI do Windows, no escopo da máquina: o arquivo copiado para outro
computador não abre. A pasta de dados ainda fica restrita a SYSTEM e Administradores pelo instalador."""
from __future__ import annotations

import ctypes
import os
import sys

_UI_PROIBIDA = 0x1
_MAQUINA = 0x4
_ENTROPIA = b"AzevedoColetorXML/senha-smtp/v1"


class _Blob(ctypes.Structure):
    _fields_ = [("cbData", ctypes.c_uint32), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _blob(b: bytes) -> _Blob:
    buf = ctypes.create_string_buffer(b, len(b))
    return _Blob(len(b), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))


def _ler(b: _Blob) -> bytes:
    try:
        return ctypes.string_at(b.pbData, b.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(b.pbData)


def _teste() -> bool:
    return sys.platform != "win32" and os.environ.get("AZCOL_TESTE") == "1"


def proteger(dados: bytes) -> bytes:
    if _teste():
        return b"TESTE:" + dados[::-1]
    ent, saida = _blob(_ENTROPIA), _Blob()
    ok = ctypes.windll.crypt32.CryptProtectData(ctypes.byref(_blob(dados)), None, ctypes.byref(ent), None, None,
                                                _UI_PROIBIDA | _MAQUINA, ctypes.byref(saida))
    if not ok:
        raise OSError("não foi possível cifrar a senha (DPAPI)")
    return _ler(saida)


def abrir(dados: bytes) -> bytes:
    if _teste():
        if not dados.startswith(b"TESTE:"):
            raise OSError("senha cifrada inválida")
        return dados[6:][::-1]
    ent, saida = _blob(_ENTROPIA), _Blob()
    ok = ctypes.windll.crypt32.CryptUnprotectData(ctypes.byref(_blob(dados)), None, ctypes.byref(ent), None, None,
                                                  _UI_PROIBIDA, ctypes.byref(saida))
    if not ok:
        raise OSError("não foi possível abrir a senha cifrada (DPAPI)")
    return _ler(saida)

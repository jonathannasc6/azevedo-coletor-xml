"""Lê as pastas vigiadas (com subpastas), inclusive .zip, e guarda no estado as notas novas.

Um arquivo só é relido quando muda (tamanho ou data). Arquivos mexidos há menos de 2 minutos ficam para a próxima
rodada, porque o emissor pode estar gravando."""
from __future__ import annotations

import logging
import os
import time
import zipfile
from collections import Counter

from .nfe import MAX_XML, Ignorado, classificar

LOG = logging.getLogger("coletor.varredura")
RECENTE_S = 120
ZIP_MAX_TOTAL = 500 * 1024 * 1024
ZIP_MAX_MEMBROS = 50_000


def _processar(dados: bytes, estado, cnpjs, desde, st: dict) -> None:
    try:
        doc = classificar(dados, cnpjs, desde)
    except Ignorado as e:
        st["ignorados"][str(e)] += 1
        return
    if estado.novo_doc(doc):
        st["novos"][doc.tipo] += 1
    else:
        st["repetidos"] += 1


def _ler_zip(caminho: str, estado, cnpjs, desde, st: dict) -> None:
    try:
        with zipfile.ZipFile(caminho) as z:
            membros = [m for m in z.infolist() if not m.is_dir() and m.filename.lower().endswith(".xml")]
            if len(membros) > ZIP_MAX_MEMBROS:
                st["ignorados"]["zip com arquivos demais"] += 1
                return
            total = 0
            for m in membros:
                if m.file_size > MAX_XML:
                    continue
                total += m.file_size
                if total > ZIP_MAX_TOTAL:
                    st["ignorados"]["zip grande demais"] += 1
                    return
                with z.open(m) as f:
                    dados = f.read(MAX_XML + 1)
                if len(dados) <= MAX_XML:
                    _processar(dados, estado, cnpjs, desde, st)
    except (zipfile.BadZipFile, OSError, RuntimeError, ValueError, NotImplementedError):
        st["ignorados"]["zip ilegível"] += 1


def varrer(pastas: list[str], estado, cnpjs: set[str], desde: str | None, agora: float | None = None,
           limite_s: float = 45 * 60) -> dict:
    agora = agora or time.time()
    inicio = time.monotonic()
    st = {"novos": Counter(), "ignorados": Counter(), "repetidos": 0, "arquivos": 0, "pastas_sumidas": [],
          "interrompida": False}
    for raiz in pastas:
        if not os.path.isdir(raiz):
            st["pastas_sumidas"].append(raiz)
            continue
        for dirpath, _dirs, arquivos in os.walk(raiz):
            if time.monotonic() - inicio > limite_s:
                st["interrompida"] = True       # continua na próxima rodada (o que já foi lido fica marcado)
                estado.commit()
                return st
            for nome in arquivos:
                low = nome.lower()
                if not low.endswith((".xml", ".zip")):
                    continue
                caminho = os.path.join(dirpath, nome)
                try:
                    s = os.stat(caminho)
                except OSError:
                    continue
                if agora - s.st_mtime < RECENTE_S or not estado.arquivo_mudou(caminho, s.st_size, s.st_mtime):
                    continue
                st["arquivos"] += 1
                if low.endswith(".xml"):
                    if s.st_size <= MAX_XML:
                        try:
                            with open(caminho, "rb") as f:
                                dados = f.read(MAX_XML + 1)
                        except OSError:
                            continue                # bloqueado agora: tenta de novo na próxima rodada
                        _processar(dados, estado, cnpjs, desde, st)
                else:
                    _ler_zip(caminho, estado, cnpjs, desde, st)
                estado.marcar_arquivo(caminho, s.st_size, s.st_mtime)
                if st["arquivos"] % 500 == 0:
                    estado.commit()
    estado.commit()
    return st

"""Procura sozinho, nos discos do computador, as pastas onde o emissor grava os XML da empresa.

Abre poucos arquivos por pasta (os mais recentes). Quando acha nota autorizada de um dos CNPJs, vigia a pasta
"raiz" daquela árvore: se a pasta achada fica dentro de pastas de ano/mês (2026\\12, 202612, Dezembro…), sobe até
acima delas, para pegar também os meses que o emissor ainda vai criar. Roda na instalação, uma vez por semana e
quando uma pasta vigiada some ou as notas param de chegar."""
from __future__ import annotations

import ctypes
import logging
import os
import re
import sys
import time
import zipfile

from .nfe import MAX_XML, Ignorado, classificar

LOG = logging.getLogger("coletor.descoberta")
AMOSTRA = 12
NOMES_FORA = {"windows", "$recycle.bin", "system volume information", "winsxs", "node_modules", ".git",
              "windowsapps", "msocache", "recovery", "perflogs", "$windows.~bt", "$windows.~ws", "$sysreset",
              "azevedocoletor", "onedrivetemp", "cache", "caches", "code cache", "gpucache", "__pycache__",
              "site-packages", "dist-packages", "packages", "assembly", "microsoft.net", "driverstore"}
MESES = "jan|fev|mar|abr|mai|jun|jul|ago|set|out|nov|dez"
_DATA = re.compile(rf"^(\d{{1,8}}|\d{{1,2}}[-_. ]\d{{2,4}}|\d{{4}}[-_. ]\d{{1,2}}([-_. ]\d{{1,2}})?|"
                   rf"({MESES})[a-zç]*([-_. ]?\d{{2,4}})?|\d{{1,2}}[-_. ]?({MESES})[a-zç]*([-_. ]?\d{{2,4}})?)$",
                   re.IGNORECASE)


def parece_data(nome: str) -> bool:
    return bool(_DATA.match(nome.strip()))


def raiz_da_arvore(pasta: str) -> str:
    """Sobe acima das pastas de data entre os 4 últimos níveis (nunca até a raiz do disco)."""
    partes = os.path.normpath(pasta).split(os.sep)
    alvo = None
    for i in range(max(1, len(partes) - 4), len(partes)):
        if parece_data(partes[i]):
            alvo = i
            break
    if alvo is None or alvo <= 1:
        return os.path.normpath(pasta)
    return os.sep.join(partes[:alvo]) or os.path.normpath(pasta)


def discos_locais() -> list[str]:
    if os.environ.get("AZCOL_DISCOS"):                  # só para teste automatizado
        return [d for d in os.environ["AZCOL_DISCOS"].split(";") if d]
    if sys.platform != "win32":
        return ["/"]
    k32 = ctypes.windll.kernel32
    mascara = k32.GetLogicalDrives()
    discos = []
    for i in range(26):
        if mascara & (1 << i):
            d = f"{chr(65 + i)}:\\"
            if k32.GetDriveTypeW(ctypes.c_wchar_p(d)) == 3:          # DRIVE_FIXED
                discos.append(d)
    return discos


def _pasta_tem_nota(dirpath: str, arquivos: list[str], cnpjs: set[str]) -> bool:
    xmls, zips = [], []
    for n in arquivos:
        low = n.lower()
        if low.endswith(".xml"):
            xmls.append(n)
        elif low.endswith(".zip"):
            zips.append(n)
    if not xmls and not zips:
        return False

    def mtime(n):
        try:
            return os.stat(os.path.join(dirpath, n)).st_mtime
        except OSError:
            return 0

    for n in sorted(xmls, key=mtime, reverse=True)[:AMOSTRA]:
        try:
            p = os.path.join(dirpath, n)
            if os.path.getsize(p) > MAX_XML:
                continue
            with open(p, "rb") as f:
                classificar(f.read(MAX_XML + 1), cnpjs)
            return True
        except Ignorado:
            continue
        except OSError:
            continue
    for n in sorted(zips, key=mtime, reverse=True)[:2]:
        try:
            with zipfile.ZipFile(os.path.join(dirpath, n)) as z:
                for m in [m for m in z.infolist() if m.filename.lower().endswith(".xml")][:5]:
                    if m.file_size > MAX_XML:
                        continue
                    try:
                        with z.open(m) as f:
                            classificar(f.read(MAX_XML + 1), cnpjs)
                        return True
                    except Ignorado:
                        continue
        except (zipfile.BadZipFile, OSError, RuntimeError, ValueError, NotImplementedError):
            continue
    return False


def descobrir(cnpjs: set[str], discos: list[str] | None = None, limite_s: float = 20 * 60,
              ignorar: list[str] | None = None) -> dict:
    """Devolve {"pastas": [raízes achadas], "completa": bool, "pastas_lidas": n}."""
    inicio = time.monotonic()
    ignorar_n = [os.path.normcase(os.path.normpath(p)) for p in (ignorar or [])]
    achadas: set[str] = set()
    lidas = 0
    completa = True
    for disco in discos if discos is not None else discos_locais():
        for dirpath, dirs, arquivos in os.walk(disco):
            lidas += 1
            if time.monotonic() - inicio > limite_s:
                completa = False
                break
            dirs[:] = [d for d in dirs if d.lower() not in NOMES_FORA and not d.startswith("$")]
            atual = os.path.normcase(os.path.normpath(dirpath))
            if any(atual == p or atual.startswith(p + os.sep) for p in ignorar_n):
                dirs[:] = []
                continue
            if _pasta_tem_nota(dirpath, arquivos, cnpjs):
                achadas.add(raiz_da_arvore(dirpath))
        if not completa:
            break
    return {"pastas": juntar(sorted(achadas)), "completa": completa, "pastas_lidas": lidas}


def juntar(pastas: list[str]) -> list[str]:
    """Tira as pastas que já estão dentro de outra da lista."""
    norm = sorted({os.path.normpath(p) for p in pastas}, key=lambda p: (len(p), p))
    final: list[str] = []
    for p in norm:
        pn = os.path.normcase(p)
        if not any(pn == os.path.normcase(f) or pn.startswith(os.path.normcase(f).rstrip(os.sep) + os.sep)
                   for f in final):
            final.append(p)
    return sorted(final)

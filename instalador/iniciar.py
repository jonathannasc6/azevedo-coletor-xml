"""Lançador do Azevedo Coletor de XML (fica em Program Files e não muda com as atualizações).

Abre a versão mais nova entre a de ProgramData\\AzevedoColetor\\app\\atual.txt (vinda da atualização automática) e
a que veio no instalador (pasta app\\ ao lado deste arquivo). Se a versão atualizada não abrir, ou quebrar 3
rodadas seguidas, volta para a anterior (ou para a do instalador) e deixa app\\rollback.json para o coletor avisar
o escritório."""
import json
import os
import re
import sys
import time
import traceback
from pathlib import Path

BASE = Path(os.environ.get("AZCOL_BASE") or Path(os.environ.get("PROGRAMDATA") or r"C:\ProgramData") / "AzevedoColetor")
APP = BASE / "app"
EMBUTIDA = Path(__file__).resolve().parent / "app"


def _tupla(v):
    try:
        return tuple(int(x) for x in v.split("."))
    except ValueError:
        return (0,)


def _versao_de(pasta):
    try:
        m = re.search(r'VERSAO = "([0-9.]+)"', (pasta / "coletor" / "__init__.py").read_text(encoding="utf-8"))
        return m.group(1) if m else ""
    except OSError:
        return ""


def _ler(nome):
    try:
        return (APP / nome).read_text().strip()
    except OSError:
        return ""


def _gravar(nome, texto):
    APP.mkdir(parents=True, exist_ok=True)
    tmp = APP / (nome + ".tmp")
    tmp.write_text(texto)
    os.replace(tmp, APP / nome)


def _apagar(nome):
    try:
        (APP / nome).unlink()
    except OSError:
        pass


def _registrar(msg):
    try:
        d = BASE / "dados"
        d.mkdir(parents=True, exist_ok=True)
        with open(d / "iniciar.log", "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")
    except OSError:
        pass


def _falhas():
    try:
        return json.loads((APP / "falhas.json").read_text())
    except (OSError, ValueError):
        return {}


def _alvo_de_volta(versao):
    anterior = _ler("anterior.txt")
    if anterior and anterior != versao and (APP / anterior / "coletor").is_dir():
        return anterior, APP / anterior
    return "", EMBUTIDA


def _voltar(versao, motivo):
    anterior, pasta = _alvo_de_volta(versao)
    if anterior:
        _gravar("atual.txt", anterior)
    else:
        _apagar("atual.txt")
    _apagar("falhas.json")
    _gravar("rollback.json", json.dumps({"versao": versao, "voltou_para": anterior or _versao_de(EMBUTIDA),
                                         "motivo": motivo[-1500:]}))
    _registrar(f"versão {versao} desfeita: {motivo.strip().splitlines()[-1] if motivo.strip() else ''}")
    return pasta


def _carregar(pasta):
    for p in [p for p in sys.path if p.startswith(str(APP)) or p.startswith(str(EMBUTIDA))]:
        sys.path.remove(p)
    sys.path.insert(0, str(pasta))
    for nome in [m for m in sys.modules if m == "coletor" or m.startswith("coletor.")]:
        del sys.modules[nome]
    import coletor.__main__ as principal          # noqa: E402
    return principal


def escolher():
    versao = _ler("atual.txt")
    if versao and (APP / versao / "coletor").is_dir() and _tupla(versao) >= _tupla(_versao_de(EMBUTIDA)):
        return versao, APP / versao
    return "", EMBUTIDA


def main():
    versao, pasta = escolher()
    try:
        principal = _carregar(pasta)
    except Exception:
        motivo = traceback.format_exc()
        if not versao:
            _registrar("não abriu: " + motivo)
            sys.exit(3)
        pasta = _voltar(versao, motivo)
        versao = ""
        principal = _carregar(pasta)
    try:
        rc = principal.main(sys.argv[1:])
    except SystemExit:
        raise
    except Exception:
        motivo = traceback.format_exc()
        _registrar("erro: " + motivo)
        if versao:
            f = _falhas()
            f[versao] = f.get(versao, 0) + 1
            _gravar("falhas.json", json.dumps(f))
            if f[versao] >= 3:
                _voltar(versao, motivo)
        sys.exit(2)
    if versao and _falhas().get(versao):
        _apagar("falhas.json")
    sys.exit(rc or 0)


if __name__ == "__main__":
    main()

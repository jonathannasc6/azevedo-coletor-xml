"""Configuração do coletor (dados\\config.json) e senha de app (dados\\senha.bin, cifrada).

O instalador grava um arquivo temporário "chave=valor" (uma por linha) com o que foi digitado; --configurar lê,
valida, cifra a senha e apaga o temporário."""
from __future__ import annotations

import json
import os
import re
from datetime import date

from . import caminhos, dpapi
from .nfe import cnpj_valido, limpar_cnpj

PADRAO = {
    "nome": "",
    "cnpjs": [],
    "remetente": "",
    "destino": "",
    "aviso": "",
    "smtp_servidor": "smtp.gmail.com",
    "smtp_porta": 465,
    "desde": "",
    "pastas": [],            # digitadas na instalação (além das achadas sozinho)
    "ignorar": [],
    "repo": "jonathannasc6/azevedo-coletor-xml",
    "dias_sem_nota_aviso": 7,
}
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class ErroConfig(ValueError):
    pass


def _arq():
    return caminhos.dados() / "config.json"


def _arq_senha():
    return caminhos.dados() / "senha.bin"


def carregar() -> dict:
    try:
        salvo = json.loads(_arq().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        salvo = {}
    return {**PADRAO, **{k: v for k, v in salvo.items() if k in PADRAO}}


def salvar(cfg: dict) -> None:
    tmp = _arq().with_suffix(".tmp")
    tmp.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, _arq())


def senha() -> str:
    return dpapi.abrir(_arq_senha().read_bytes()).decode("utf-8")


def tem_senha() -> bool:
    return _arq_senha().exists()


def inicio_padrao(hoje: date | None = None) -> str:
    """Primeiro dia do mês anterior."""
    hoje = hoje or date.today()
    ano, mes = (hoje.year - 1, 12) if hoje.month == 1 else (hoje.year, hoje.month - 1)
    return f"{ano:04d}-{mes:02d}-01"


def _data(v: str) -> str:
    v = v.strip()
    m = re.match(r"^(\d{2})/(\d{2})/(\d{4})$", v) or re.match(r"^(\d{4})-(\d{2})-(\d{2})$", v)
    if not m:
        raise ErroConfig("Data de início inválida (use dd/mm/aaaa).")
    d, mth, a = (m.group(1), m.group(2), m.group(3)) if "/" in v else (m.group(3), m.group(2), m.group(1))
    try:
        return date(int(a), int(mth), int(d)).isoformat()
    except ValueError:
        raise ErroConfig("Data de início inválida.") from None


def validar(dados: dict, senha_digitada: str | None, exigir_senha: bool) -> dict:
    cfg = {**carregar()}
    cnpjs = [limpar_cnpj(c) for c in re.split(r"[,;\s]+", dados.get("cnpjs", "")) if c.strip()]
    if not cnpjs:
        raise ErroConfig("Informe ao menos um CNPJ da empresa.")
    ruins = [c for c in cnpjs if not cnpj_valido(c)]
    if ruins:
        raise ErroConfig("CNPJ inválido: " + ", ".join(ruins))
    for campo, rotulo in (("remetente", "e-mail remetente"), ("destino", "e-mail de destino")):
        v = (dados.get(campo) or "").strip()
        if not _EMAIL.match(v):
            raise ErroConfig(f"Informe o {rotulo} corretamente.")
        cfg[campo] = v
    aviso = (dados.get("aviso") or "").strip()
    if aviso and not _EMAIL.match(aviso):
        raise ErroConfig("E-mail para avisos inválido.")
    if exigir_senha and not (senha_digitada or "").strip():
        raise ErroConfig("Informe a senha de app do e-mail remetente.")
    cfg.update(nome=(dados.get("nome") or "").strip()[:120], cnpjs=sorted(set(cnpjs)), aviso=aviso,
               desde=_data(dados["desde"]) if (dados.get("desde") or "").strip() else (cfg.get("desde")
                                                                                       or inicio_padrao()))
    pastas = [p.strip() for p in (dados.get("pastas") or "").split(";") if p.strip()]
    if pastas:
        cfg["pastas"] = pastas
    if (dados.get("smtp_servidor") or "").strip():
        cfg["smtp_servidor"] = dados["smtp_servidor"].strip()
    if (dados.get("smtp_porta") or "").strip():
        try:
            cfg["smtp_porta"] = int(dados["smtp_porta"])
        except ValueError:
            raise ErroConfig("Porta SMTP inválida.") from None
    return cfg


def ler_arquivo_instalador(caminho: str) -> dict:
    """Linhas "chave=valor" (o instalador grava em UTF-16 com BOM; à mão pode ser UTF-8)."""
    with open(caminho, "rb") as f:
        bruto = f.read(64 * 1024)
    texto = bruto.decode("utf-16") if bruto[:2] in (b"\xff\xfe", b"\xfe\xff") else bruto.decode("utf-8-sig", "replace")
    dados = {}
    for linha in texto.splitlines():
        if "=" in linha and not linha.lstrip().startswith(("[", ";", "#")):
            k, v = linha.split("=", 1)
            dados[k.strip().lower()] = v.strip()
    return dados


def validar_arquivo(caminho: str) -> dict:
    """Só confere (não grava nem apaga): usado pelo instalador antes de seguir."""
    dados = ler_arquivo_instalador(caminho)
    return validar(dados, dados.get("senha", ""), exigir_senha=not tem_senha())


def exportar_ini(caminho: str) -> None:
    """Grava a configuração atual (sem a senha) para o instalador preencher a tela numa reinstalação."""
    c = carregar()
    desde = c.get("desde") or ""
    if desde:
        a, m, d = desde.split("-")
        desde = f"{d}/{m}/{a}"
    linhas = ["[coletor]", f"nome={c.get('nome', '')}", f"cnpjs={', '.join(c.get('cnpjs') or [])}",
              f"remetente={c.get('remetente', '')}", f"destino={c.get('destino', '')}", f"aviso={c.get('aviso', '')}",
              f"desde={desde}", f"pastas={';'.join(c.get('pastas') or [])}"]
    with open(caminho, "w", encoding="utf-16") as f:
        f.write("\r\n".join(linhas) + "\r\n")


def apagar_com_cuidado(caminho: str) -> None:
    try:
        tam = os.path.getsize(caminho)
        with open(caminho, "r+b") as f:
            f.write(b"\0" * tam)
        os.remove(caminho)
    except OSError:
        pass


def configurar(caminho_arquivo: str) -> dict:
    try:
        dados = ler_arquivo_instalador(caminho_arquivo)
        senha_digitada = dados.pop("senha", "").strip()
        cfg = validar(dados, senha_digitada, exigir_senha=not tem_senha())
        if senha_digitada:
            _arq_senha().write_bytes(dpapi.proteger(senha_digitada.replace(" ", "").encode("utf-8")))
        salvar(cfg)
        return cfg
    finally:
        apagar_com_cuidado(caminho_arquivo)

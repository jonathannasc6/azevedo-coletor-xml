"""Decide se um arquivo XML é uma nota de venda da empresa que pode ir ao escritório.

Só passa o que a SEFAZ autorizou e que foi emitido pelos CNPJs configurados:
- nfeProc de NF-e (55) ou NFC-e (65), ambiente de produção, protocolo com cStat 100 ou 150 da própria chave;
- procEventoNFe (cancelamento, carta de correção etc.) de nota desses CNPJs, com retorno 135 ou 136.
O conteúdo é mandado exatamente como está no disco: nada é montado, corrigido ou reescrito.
"""
from __future__ import annotations

import hashlib
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass

MAX_XML = 10 * 1024 * 1024
AUTORIZADA = {"100", "150"}            # autorizado / autorizado fora de prazo
EVENTO_OK = {"135", "136"}             # evento registrado e vinculado / registrado sem vínculo
MODELOS = {"55": "NFE", "65": "NFCE"}
_CHAVE = re.compile(r"^[0-9]{6}[0-9A-Z]{14}[0-9]{24}$")    # CNPJ alfanumérico (NT 2026.004) nas posições 7–20
_CNPJ = re.compile(r"^[0-9A-Z]{12}[0-9]{2}$")


class Ignorado(Exception):
    """O arquivo não é (ou ainda não é) uma nota para mandar; a mensagem diz o porquê."""


@dataclass
class Doc:
    ident: str          # chave única no estado (tipo + chave [+ evento])
    tipo: str           # NFE, NFCE ou EVENTO
    chave: str
    data: str           # AAAA-MM-DD da emissão (ou do evento)
    nome: str           # nome do arquivo dentro do lote
    conteudo: bytes
    sha256: str


def _valor(c: str) -> int:
    return ord(c) - 48                  # regra do CNPJ alfanumérico: valor = código ASCII − 48


def chave_valida(ch: str) -> bool:
    if not _CHAVE.match(ch or ""):
        return False
    soma, peso = 0, 2
    for c in reversed(ch[:43]):
        soma += _valor(c) * peso
        peso = 2 if peso == 9 else peso + 1
    dv = 11 - soma % 11
    return int(ch[43]) == (0 if dv >= 10 else dv)


def cnpj_valido(cnpj: str) -> bool:
    cnpj = (cnpj or "").upper()
    if not _CNPJ.match(cnpj) or len(set(cnpj)) == 1:
        return False
    for tam in (12, 13):
        pesos = list(range(tam - 7, 1, -1)) + list(range(9, 1, -1))
        soma = sum(_valor(c) * p for c, p in zip(cnpj[:tam], pesos))
        dv = 0 if soma % 11 < 2 else 11 - soma % 11
        if int(cnpj[tam]) != dv:
            return False
    return True


def limpar_cnpj(v: str) -> str:
    return re.sub(r"[^0-9A-Za-z]", "", v or "").upper()


def _local(tag) -> str:
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _filho(el, *nomes):
    cur = el
    for n in nomes:
        if cur is None:
            return None
        cur = next((c for c in cur if _local(c.tag) == n), None)
    return cur


def _txt(el, *nomes) -> str:
    e = _filho(el, *nomes)
    return (e.text or "").strip() if e is not None else ""


def classificar(dados: bytes, cnpjs: set[str], desde: str | None = None) -> Doc:
    """Devolve o Doc a mandar ou levanta Ignorado com o motivo."""
    if len(dados) > MAX_XML:
        raise Ignorado("arquivo grande demais para ser uma nota")
    cabeca = dados[:4096].lower()
    if b"<!doctype" in cabeca or b"<!entity" in cabeca:
        raise Ignorado("XML com DOCTYPE (recusado por segurança)")
    if b"nfeProc" not in dados and b"procEventoNFe" not in dados:
        if b"<NFe" in dados or b":NFe" in dados:
            raise Ignorado("NF-e sem protocolo de autorização")
        raise Ignorado("não é NF-e/NFC-e")
    try:
        raiz = ET.fromstring(dados)
    except ET.ParseError:
        raise Ignorado("XML ilegível") from None
    nome = _local(raiz.tag)
    if nome == "nfeProc":
        doc = _nota(raiz, dados, cnpjs)
    elif nome == "procEventoNFe":
        doc = _evento(raiz, dados, cnpjs)
    else:
        raise Ignorado("não é NF-e/NFC-e autorizada")
    if desde and doc.data and doc.data < desde:
        raise Ignorado("anterior à data de início")
    return doc


def _nota(raiz, dados: bytes, cnpjs: set[str]) -> Doc:
    inf = _filho(raiz, "NFe", "infNFe")
    if inf is None:
        raise Ignorado("nfeProc sem infNFe")
    ident = inf.get("Id", "")
    chave = ident[3:] if ident.startswith("NFe") else ""
    if not chave_valida(chave):
        raise Ignorado("chave de acesso inválida")
    tipo = MODELOS.get(chave[20:22])
    if not tipo:
        raise Ignorado("modelo não é 55 nem 65")
    if _txt(inf, "ide", "tpAmb") != "1":
        raise Ignorado("nota de homologação (teste)")
    emit = limpar_cnpj(_txt(inf, "emit", "CNPJ") or _txt(inf, "emit", "CPF"))
    if emit not in cnpjs:
        raise Ignorado("emitida por outro CNPJ")
    prot = _filho(raiz, "protNFe", "infProt")
    if prot is None or _txt(prot, "cStat") not in AUTORIZADA or _txt(prot, "chNFe") != chave:
        raise Ignorado("nota sem autorização da SEFAZ")
    dh = _txt(inf, "ide", "dhEmi") or _txt(inf, "ide", "dEmi")
    return Doc(ident=f"{tipo}:{chave}", tipo=tipo, chave=chave, data=dh[:10], nome=f"{chave}-procNFe.xml",
               conteudo=dados, sha256=hashlib.sha256(dados).hexdigest())


def _evento(raiz, dados: bytes, cnpjs: set[str]) -> Doc:
    ev = _filho(raiz, "evento", "infEvento")
    ret = _filho(raiz, "retEvento", "infEvento")
    if ev is None or ret is None:
        raise Ignorado("evento incompleto")
    chave = _txt(ev, "chNFe")
    if not chave_valida(chave) or chave[20:22] not in MODELOS:
        raise Ignorado("chave de acesso inválida no evento")
    if chave[6:20] not in cnpjs:
        raise Ignorado("evento de nota de outro CNPJ")
    if _txt(ev, "tpAmb") != "1":
        raise Ignorado("evento de homologação (teste)")
    if _txt(ret, "cStat") not in EVENTO_OK:
        raise Ignorado("evento não registrado pela SEFAZ")
    tp, seq = _txt(ev, "tpEvento"), (_txt(ev, "nSeqEvento") or "1")
    if not tp.isdigit() or not seq.isdigit():
        raise Ignorado("evento sem tipo")
    return Doc(ident=f"EVT:{chave}:{tp}:{seq}", tipo="EVENTO", chave=chave, data=_txt(ev, "dhEvento")[:10],
               nome=f"{chave}-{tp}-{seq}-procEventoNFe.xml", conteudo=dados,
               sha256=hashlib.sha256(dados).hexdigest())

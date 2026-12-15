"""Atualização automática, uma vez por dia, pela última versão publicada no ramo "atualizacoes" do repositório.

Só instala pacote assinado com a chave do escritório (Ed25519; a chave pública está abaixo, a privada nunca vai
para o repositório). Pacote sem assinatura válida, com versão diferente da anunciada ou com caminho estranho dentro
do .zip é recusado. A versão nova vai para app\\<versão>; o iniciar.py passa a usá-la e volta sozinho para a
anterior se a nova não abrir."""
from __future__ import annotations

import io
import json
import logging
import os
import shutil
import ssl
import time
import urllib.request
import zipfile
from pathlib import Path

from . import VERSAO, caminhos

LOG = logging.getLogger("coletor.atualizacao")
CHAVE_PUBLICA = bytes.fromhex("ed11ad7671b46d87047ed63ae3edaa9f63aae546a9594662d3e88636454f1fa6")
MAX_PACOTE = 20 * 1024 * 1024
DIA = 86400
RAMO = "atualizacoes"


class ErroAtualizacao(RuntimeError):
    pass


def versao_tupla(v: str) -> tuple[int, ...]:
    try:
        return tuple(int(x) for x in v.strip().lstrip("vV").split("."))
    except ValueError:
        return (0,)


def _baixar(url: str, limite: int = MAX_PACOTE) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": f"AzevedoColetorXML/{VERSAO}",
                                               "Accept": "application/octet-stream, application/json"})
    with urllib.request.urlopen(req, timeout=60, context=ssl.create_default_context()) as r:
        dados = r.read(limite + 1)
    if len(dados) > limite:
        raise ErroAtualizacao("arquivo de atualização grande demais")
    return dados


def verificar_assinatura(pacote: bytes, assinatura: bytes, chave: bytes = CHAVE_PUBLICA) -> None:
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    try:
        Ed25519PublicKey.from_public_bytes(chave).verify(assinatura, pacote)
    except (InvalidSignature, ValueError):
        raise ErroAtualizacao("assinatura do pacote inválida") from None


def instalar_pacote(pacote: bytes, versao: str, destino_app: Path | None = None) -> Path:
    """Extrai em app\\<versão> (de forma segura) e troca atual.txt/anterior.txt."""
    app = destino_app or caminhos.app()
    final = app / versao
    tmp = app / f"{versao}.baixando"
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    with zipfile.ZipFile(io.BytesIO(pacote)) as z:
        nomes = z.namelist()
        if "coletor/__init__.py" not in nomes:
            raise ErroAtualizacao("pacote sem o coletor")
        for n in nomes:
            p = Path(n)
            if p.is_absolute() or ".." in p.parts or ":" in n or n.startswith(("/", "\\")):
                raise ErroAtualizacao("pacote com caminho inválido")
        texto = z.read("coletor/__init__.py").decode("utf-8", "replace")
        if f'VERSAO = "{versao}"' not in texto:
            raise ErroAtualizacao("versão do pacote não confere com a anunciada")
        z.extractall(tmp)
    shutil.rmtree(final, ignore_errors=True)
    os.replace(tmp, final)
    atual = (app / "atual.txt").read_text().strip() if (app / "atual.txt").exists() else ""
    if atual and atual != versao:
        _gravar(app / "anterior.txt", atual)
    _gravar(app / "atual.txt", versao)
    (app / "falhas.json").unlink(missing_ok=True)
    return final


def _gravar(arq: Path, texto: str) -> None:
    tmp = arq.with_suffix(".tmp")
    tmp.write_text(texto)
    os.replace(tmp, arq)


def _raw(repo: str, arquivo: str) -> str:
    return f"https://raw.githubusercontent.com/{repo}/{RAMO}/{arquivo}"


def verificar(estado, cfg: dict, agora: float | None = None, baixar=_baixar, forcar: bool = False) -> str:
    """Devolve a versão instalada agora (ou "" se nada mudou).

    O ramo "atualizacoes" do repositório tem ultima.json ({"versao", "pacote", "assinatura"}) e os arquivos. O
    ultima.json não é confiável por si: o que vale é a assinatura do pacote e a versão dentro dele."""
    agora = agora or time.time()
    if not forcar and agora - estado.getf("atualizacao_em") < DIA:
        return ""
    estado.set("atualizacao_em", str(agora))
    repo = cfg.get("repo") or ""
    if not repo or "/" not in repo:
        return ""
    info = json.loads(baixar(_raw(repo, "ultima.json"), 64 * 1024))
    tag = str(info.get("versao") or "").lstrip("vV")
    if not tag or versao_tupla(tag) <= versao_tupla(VERSAO):
        return ""
    if estado.get("versao_recusada") == tag:
        return ""                                   # já voltou desta versão uma vez; espera a próxima
    nome = f"coletor-app-{tag}.zip"
    if info.get("pacote") != nome or info.get("assinatura") != f"{nome}.sig":
        raise ErroAtualizacao(f"a versão {tag} não tem pacote assinado")
    pacote = baixar(_raw(repo, nome))
    assinatura = baixar(_raw(repo, f"{nome}.sig"), 1024)
    verificar_assinatura(pacote, assinatura)
    instalar_pacote(pacote, tag)
    LOG.info("atualizado para %s (vale a partir da próxima rodada)", tag)
    return tag


def limpar_versoes_antigas(app: Path | None = None) -> None:
    app = app or caminhos.app()
    manter = {VERSAO}
    for arq in ("atual.txt", "anterior.txt"):
        try:
            manter.add((app / arq).read_text().strip())
        except OSError:
            pass
    for p in app.iterdir():
        if p.is_dir() and p.name not in manter:
            shutil.rmtree(p, ignore_errors=True)

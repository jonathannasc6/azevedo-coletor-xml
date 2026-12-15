"""Sinal de vida diário e avisos de problema, para o escritório saber se o coletor parou sem ir ao cliente.

- Sinal de vida: 1 e-mail por dia para a caixa do Captura (sem anexo; o Captura só importa anexos).
- Avisos: para o e-mail de avisos (ou, se vazio, a caixa do Captura), no máximo 1 por dia de cada tipo:
  nenhuma pasta com notas, pasta sumiu, notas pararam de aparecer, envio falhando, atualização desfeita."""
from __future__ import annotations

import logging
import time

from . import VERSAO
from .envio import ErroEnvio, enviar_texto

LOG = logging.getLogger("coletor.sinal")
DIA = 86400


def _ident(cfg: dict) -> str:
    return f"{cfg.get('nome') or 'empresa'} | CNPJ {', '.join(cfg.get('cnpjs') or [])}"


def resumo(estado, cfg: dict, pastas: list[str], extra: str = "") -> str:
    linhas = [f"Azevedo Coletor de XML {VERSAO}", _ident(cfg), "", "Pastas vigiadas:"]
    linhas += [f"  {p}" for p in pastas] or ["  (nenhuma)"]
    linhas += ["", "Notas por mês (achadas / enviadas):"]
    for mes, tipo, achadas, enviadas in estado.resumo_meses():
        linhas.append(f"  {mes} {tipo}: {achadas} / {enviadas or 0}")
    linhas.append(f"\nAguardando envio: {estado.qtd_pendentes()}")
    ult = estado.ultimo_envio_ok()
    linhas.append("Último envio: " + (time.strftime("%d/%m/%Y %H:%M", time.localtime(ult)) if ult else "nenhum"))
    erro = estado.ultimo_erro_envio()
    if erro and (not ult or erro[0] > ult):
        linhas.append(f"Último erro de envio: {erro[1]}")
    if extra:
        linhas += ["", extra]
    return "\n".join(linhas) + "\n"


def problemas(estado, cfg: dict, pastas: list[str], sumidas: list[str], agora: float,
              rollback: str = "") -> dict[str, str]:
    p: dict[str, str] = {}
    if not pastas:
        p["sem_pasta"] = ("Não encontrei no computador nenhuma pasta com notas autorizadas desta empresa. "
                          "Confira se o emissor grava os XML neste computador.")
    if sumidas:
        p["pasta_sumiu"] = "Estas pastas vigiadas não existem mais:\n" + "\n".join(f"  {s}" for s in sumidas)
    ult = estado.ultimo_achado()
    dias = int(cfg.get("dias_sem_nota_aviso") or 7)
    if ult and agora - ult > dias * DIA:
        p["sem_nota"] = f"Nenhuma nota nova apareceu nas pastas há mais de {dias} dias."
    pend = estado.qtd_pendentes()
    ok = estado.ultimo_envio_ok() or estado.getf("instalado_em")
    if pend and ok and agora - ok > DIA:
        erro = estado.ultimo_erro_envio()
        p["envio"] = f"{pend} nota(s) esperando envio há mais de 1 dia." + (f" Erro: {erro[1]}" if erro else "")
    if rollback:
        p["atualizacao"] = rollback
    return p


def rodar(estado, cfg: dict, senha: str, pastas: list[str], sumidas: list[str], agora: float | None = None,
          rollback: str = "", fabrica=None) -> dict:
    agora = agora or time.time()
    feito = {"sinal": False, "avisos": []}
    if agora - estado.getf("sinal_em") >= DIA - 600:
        try:
            enviar_texto(cfg, senha, f"Coletor XML | sinal de vida | {_ident(cfg)}",
                         resumo(estado, cfg, pastas), fabrica=fabrica)
            estado.set("sinal_em", str(agora))
            feito["sinal"] = True
        except ErroEnvio as e:
            LOG.warning("sinal de vida: %s", e)
    for tipo, texto in problemas(estado, cfg, pastas, sumidas, agora, rollback).items():
        if agora - estado.getf(f"aviso_{tipo}") < DIA - 600:
            continue
        try:
            enviar_texto(cfg, senha, f"Coletor XML | ATENÇÃO | {_ident(cfg)}",
                         resumo(estado, cfg, pastas, "PROBLEMA: " + texto),
                         para=cfg.get("aviso") or None, fabrica=fabrica)
            estado.set(f"aviso_{tipo}", str(agora))
            feito["avisos"].append(tipo)
        except ErroEnvio as e:
            LOG.warning("aviso %s: %s", tipo, e)
    return feito

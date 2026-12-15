"""Comandos do coletor (chamados pela tarefa agendada e pelo instalador).

  --rodar                 uma rodada completa: atualização, pastas, leitura, envio, sinal de vida, situação
  --configurar ARQUIVO    lê o arquivo temporário do instalador, cifra a senha e apaga o arquivo
  --testar-envio          manda um e-mail de teste para a caixa do Captura
  --instalar-tarefa PASTA cria a tarefa agendada (PASTA = onde estão python\\ e iniciar.py)
  --remover-tarefa | --rodar-agora | --situacao | --versao
"""
from __future__ import annotations

import json
import logging
import logging.handlers
import os
import sys
import time

from . import VERSAO, atualizacao, caminhos, config, descoberta, envio, sinal, situacao, tarefa, varredura
from .estado import Estado
from .trava import Ocupado, Trava

LOG = logging.getLogger("coletor")
DIA = 86400


def _log(console: bool) -> None:
    raiz = logging.getLogger()
    if raiz.handlers:
        return
    raiz.setLevel(logging.INFO)
    h = logging.handlers.RotatingFileHandler(caminhos.dados() / "coletor.log", maxBytes=1_000_000, backupCount=3,
                                             encoding="utf-8")
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    raiz.addHandler(h)
    if console and sys.stdout:
        raiz.addHandler(logging.StreamHandler(sys.stdout))


def _rollback(est) -> str:
    arq = caminhos.app() / "rollback.json"
    if not arq.exists():
        return ""
    try:
        info = json.loads(arq.read_text())
    except (OSError, ValueError):
        info = {}
    try:
        arq.unlink()
    except OSError:
        pass
    if info.get("versao"):
        est.set("versao_recusada", str(info["versao"]))
    return (f"A atualização para a versão {info.get('versao', '?')} falhou e o coletor voltou sozinho para a "
            f"versão {info.get('voltou_para', '?')}. Motivo: {str(info.get('motivo', '')).strip()[-400:]}")


def _pastas(cfg: dict, est) -> list[str]:
    auto = json.loads(est.get("pastas_auto") or "[]")
    ign = [os.path.normcase(os.path.normpath(p)) for p in cfg.get("ignorar") or []]
    return [p for p in descoberta.juntar(list(cfg.get("pastas") or []) + auto)
            if os.path.normcase(os.path.normpath(p)) not in ign]


def _precisa_descobrir(est, pastas: list[str], agora: float) -> bool:
    ult = est.getf("descoberta_em")
    if not ult or agora - ult > 7 * DIA:
        return True
    if any(not os.path.isdir(p) for p in pastas):
        return agora - ult > 3600 * 6
    achado = est.ultimo_achado()
    if not pastas or (achado and agora - achado > 3 * DIA):
        return agora - ult > DIA
    return False


def rodar(fabrica=None, baixar=None, discos=None, agora: float | None = None) -> int:
    agora = agora or time.time()
    cfg = config.carregar()
    if not cfg.get("cnpjs"):
        LOG.error("coletor sem configuração (reinstale informando o CNPJ)")
        return 4
    est = Estado(caminhos.dados() / "estado.db")
    try:
        if not est.get("instalado_em"):
            est.set("instalado_em", str(agora))
        cnpjs = set(cfg["cnpjs"])
        aviso_rollback = _rollback(est)
        try:
            kw = {"baixar": baixar} if baixar else {}
            atualizacao.verificar(est, cfg, agora=agora, **kw)
        except Exception as e:          # sem internet, GitHub fora etc.: tenta amanhã
            LOG.warning("atualização: %s", e)
        try:
            atualizacao.limpar_versoes_antigas()
        except OSError:
            pass

        pastas = _pastas(cfg, est)
        if _precisa_descobrir(est, pastas, agora):
            LOG.info("procurando pastas com notas…")
            res = descoberta.descobrir(cnpjs, discos=discos, ignorar=cfg.get("ignorar"))
            est.set("pastas_auto", json.dumps(res["pastas"], ensure_ascii=False))
            est.set("descoberta_em", str(agora))
            LOG.info("pastas achadas: %s (%s pastas lidas%s)", res["pastas"], res["pastas_lidas"],
                     "" if res["completa"] else ", busca interrompida pelo tempo")
            pastas = _pastas(cfg, est)
        sumidas = [p for p in pastas if not os.path.isdir(p)]
        existentes = [p for p in pastas if p not in sumidas]

        st = varredura.varrer(existentes, est, cnpjs, cfg.get("desde") or None, agora=agora)
        LOG.info("leitura: %s arquivos novos/alterados, notas novas %s", st["arquivos"], dict(st["novos"]))

        try:
            senha = config.senha()
        except OSError as e:
            LOG.error("senha do e-mail: %s", e)
            senha = ""
        if senha:
            env = envio.enviar_pendentes(est, cfg, senha, fabrica)
            if env["notas"] or env["erro"]:
                LOG.info("envio: %s", env)
            sinal.rodar(est, cfg, senha, existentes, sumidas, agora=agora, rollback=aviso_rollback, fabrica=fabrica)
        problemas = sinal.problemas(est, cfg, existentes, sumidas, agora, aviso_rollback)
        if not senha:
            problemas["senha"] = "A senha do e-mail não abre neste computador; reinstale o coletor."
        situacao.escrever(est, cfg, existentes, problemas, agora)
        return 0
    finally:
        est.fechar()


def configurar(arquivo: str) -> int:
    antes = config.carregar()
    try:
        cfg = config.configurar(arquivo)
    except config.ErroConfig as e:
        print(f"ERRO: {e}")
        return 1
    if antes.get("cnpjs") != cfg["cnpjs"] or antes.get("desde") != cfg["desde"]:
        est = Estado(caminhos.dados() / "estado.db")
        try:
            est.c.execute("DELETE FROM arquivos")
            if antes.get("cnpjs") != cfg["cnpjs"]:
                est.set("descoberta_em", "0")
        finally:
            est.fechar()
    print(f"Configurado: {cfg['nome']} ({', '.join(cfg['cnpjs'])}), notas a partir de {cfg['desde']}.")
    return 0


def testar_envio(fabrica=None) -> int:
    cfg = config.carregar()
    try:
        envio.enviar_texto(cfg, config.senha(), f"Coletor XML | instalado | {cfg.get('nome')} | "
                                                f"CNPJ {', '.join(cfg.get('cnpjs') or [])}",
                           f"O Azevedo Coletor de XML {VERSAO} foi instalado e consegue enviar e-mail.\n"
                           f"Os XML de venda chegarão nesta caixa automaticamente.\n", fabrica=fabrica)
    except (envio.ErroEnvio, OSError) as e:
        print(f"ERRO: {e}")
        return 1
    print(f"E-mail de teste enviado para {cfg['destino']}.")
    return 0


def main(argv: list[str]) -> int:
    cmd = argv[0] if argv else "--rodar"
    _log(console=cmd != "--rodar")
    if cmd == "--versao":
        print(VERSAO)
        return 0
    if cmd == "--configurar" and len(argv) > 1:
        return configurar(argv[1])
    if cmd == "--validar" and len(argv) > 1:
        try:
            config.validar_arquivo(argv[1])
        except config.ErroConfig as e:
            print(f"ERRO: {e}")
            return 1
        print("OK")
        return 0
    if cmd == "--exportar-config" and len(argv) > 1:
        config.exportar_ini(argv[1])
        return 0
    if cmd == "--instalar-tarefa" and len(argv) > 1:
        try:
            tarefa.instalar(argv[1])
        except (RuntimeError, OSError) as e:
            print(f"ERRO: {e}")
            return 1
        return 0
    if cmd == "--remover-tarefa":
        tarefa.remover()
        return 0
    if cmd == "--rodar-agora":
        tarefa.rodar_agora()
        return 0
    if cmd == "--testar-envio":
        return testar_envio()
    if cmd == "--situacao":
        print((caminhos.situacao() / "situacao.html").as_posix())
        return 0
    if cmd == "--rodar":
        try:
            with Trava(caminhos.dados() / "coletor.lock"):
                return rodar()
        except Ocupado:
            LOG.info("outra rodada em andamento; esta foi pulada")
            return 0
    print(__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

"""Manda ao escritório, por e-mail, as notas novas em lotes .zip (até ~14 MB por e-mail).

Uma nota só é marcada como enviada depois que o servidor de e-mail aceitou a mensagem; se falhar, tenta de novo na
próxima rodada. O e-mail vai para a caixa que o Captura lê; o Captura separa por empresa e ignora repetidos."""
from __future__ import annotations

import io
import logging
import os
import smtplib
import socket
import ssl
import time
import zipfile
from email.message import EmailMessage
from email.utils import formatdate, make_msgid

from . import VERSAO

LOG = logging.getLogger("coletor.envio")
LIMITE_ZIP = 14 * 1024 * 1024
MAX_POR_LOTE = 3000
MAX_LOTES = 20


class ErroEnvio(RuntimeError):
    pass


class _SmtpPasta:
    """Só para teste automatizado (variável AZCOL_SMTP_PASTA): grava as mensagens como .eml numa pasta."""

    def __init__(self, pasta: str):
        self.pasta = pasta

    def login(self, usuario, senha):
        pass

    def send_message(self, m):
        os.makedirs(self.pasta, exist_ok=True)
        with open(os.path.join(self.pasta, f"{time.time_ns()}.eml"), "wb") as f:
            f.write(bytes(m))

    def quit(self):
        pass


def _conectar(cfg: dict, senha: str, fabrica=None):
    if fabrica is None and os.environ.get("AZCOL_SMTP_PASTA"):
        return _SmtpPasta(os.environ["AZCOL_SMTP_PASTA"])
    ctx = ssl.create_default_context()
    porta = int(cfg.get("smtp_porta") or 465)
    try:
        if fabrica:
            s = fabrica(cfg["smtp_servidor"], porta)
        elif porta == 465:
            s = smtplib.SMTP_SSL(cfg["smtp_servidor"], porta, context=ctx, timeout=90)
        else:
            s = smtplib.SMTP(cfg["smtp_servidor"], porta, timeout=90)
            s.starttls(context=ctx)
        s.login(cfg["remetente"], senha)
        return s
    except smtplib.SMTPAuthenticationError:
        raise ErroEnvio("o e-mail recusou a senha de app do remetente") from None
    except (OSError, smtplib.SMTPException, socket.timeout) as e:
        raise ErroEnvio(f"sem conexão com o servidor de e-mail ({type(e).__name__})") from None


def _mensagem(cfg: dict, assunto: str, corpo: str, anexo: tuple[str, bytes] | None = None,
              para: str | None = None) -> EmailMessage:
    m = EmailMessage()
    m["From"] = cfg["remetente"]
    m["To"] = para or cfg["destino"]
    m["Subject"] = assunto
    m["Date"] = formatdate(localtime=True)
    m["Message-ID"] = make_msgid(domain="coletor.azevedo")
    m["X-Azevedo-Coletor"] = VERSAO
    m.set_content(corpo)
    if anexo:
        m.add_attachment(anexo[1], maintype="application", subtype="zip", filename=anexo[0])
    return m


def _identificacao(cfg: dict) -> str:
    return f"{cfg.get('nome') or 'empresa'} | CNPJ {', '.join(cfg.get('cnpjs') or [])}"


def enviar_pendentes(estado, cfg: dict, senha: str, fabrica=None) -> dict:
    res = {"lotes": 0, "notas": 0, "erro": ""}
    if not estado.qtd_pendentes():
        return res
    smtp = None
    try:
        smtp = _conectar(cfg, senha, fabrica)
        for _ in range(MAX_LOTES):
            linhas = estado.pendentes(MAX_POR_LOTE)
            if not linhas:
                break
            buf = io.BytesIO()
            idents: list[str] = []
            with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
                for ident, nome, conteudo in linhas:
                    if idents and buf.tell() > LIMITE_ZIP:
                        break
                    if conteudo is None:
                        continue
                    z.writestr(nome, conteudo)
                    idents.append(ident)
            if not idents:
                break
            lote = estado.novo_lote()
            carimbo = time.strftime("%Y%m%d-%H%M%S")
            cnpj = (cfg.get("cnpjs") or ["?"])[0]
            nome_zip = f"xml_{cnpj}_{carimbo}_{lote}.zip"
            dados = buf.getvalue()
            msg = _mensagem(cfg, f"Coletor XML | {_identificacao(cfg)} | lote {lote} | {len(idents)} XML",
                            f"Lote {lote} do Azevedo Coletor de XML {VERSAO}.\n{_identificacao(cfg)}\n"
                            f"{len(idents)} arquivo(s) XML autorizados pela SEFAZ, sem alteração.\n",
                            (nome_zip, dados))
            try:
                smtp.send_message(msg)
            except (OSError, smtplib.SMTPException) as e:
                estado.fechar_lote(lote, idents, len(dados), False, f"{type(e).__name__}")
                raise ErroEnvio(f"o servidor de e-mail não aceitou o lote ({type(e).__name__})") from None
            estado.fechar_lote(lote, idents, len(dados), True)
            res["lotes"] += 1
            res["notas"] += len(idents)
            LOG.info("lote %s enviado: %s XML, %s bytes", lote, len(idents), len(dados))
    except ErroEnvio as e:
        res["erro"] = str(e)
        LOG.warning("envio: %s", e)
    finally:
        if smtp is not None:
            try:
                smtp.quit()
            except (OSError, smtplib.SMTPException):
                pass
    return res


def enviar_texto(cfg: dict, senha: str, assunto: str, corpo: str, para: str | None = None, fabrica=None) -> None:
    smtp = _conectar(cfg, senha, fabrica)
    try:
        smtp.send_message(_mensagem(cfg, assunto, corpo, para=para))
    except (OSError, smtplib.SMTPException) as e:
        raise ErroEnvio(f"o servidor de e-mail não aceitou a mensagem ({type(e).__name__})") from None
    finally:
        try:
            smtp.quit()
        except (OSError, smtplib.SMTPException):
            pass

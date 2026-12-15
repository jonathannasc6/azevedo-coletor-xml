"""Página simples (situacao\\situacao.html) com a situação do coletor, aberta pelo atalho do menu Iniciar."""
from __future__ import annotations

import html
import os
import time

from . import VERSAO, caminhos


def _h(v) -> str:
    return html.escape(str(v), quote=True)


def escrever(estado, cfg: dict, pastas: list[str], problemas: dict[str, str], agora: float | None = None) -> str:
    agora = agora or time.time()
    ok = not problemas
    cor, texto = ("#15803D", "Funcionando") if ok else ("#B45309", "Precisa de atenção")
    meses = "".join(f"<tr><td>{_h(m)}</td><td>{_h(t)}</td><td>{a}</td><td>{e or 0}</td></tr>"
                    for m, t, a, e in estado.resumo_meses())
    ult = estado.ultimo_envio_ok()
    probs = "".join(f"<li>{_h(v)}</li>" for v in problemas.values())
    corpo = f"""<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">
<meta http-equiv="refresh" content="300"><title>Azevedo Coletor de XML</title>
<style>body{{font-family:Segoe UI,Arial,sans-serif;margin:24px;color:#1F2933;max-width:760px}}
table{{border-collapse:collapse;width:100%}}td,th{{border-bottom:1px solid #E3E7EC;padding:6px 8px;text-align:left}}
.s{{padding:10px 14px;border-radius:8px;color:#fff;background:{cor};display:inline-block}}small{{color:#4B5563}}</style>
</head><body><h1>Azevedo Coletor de XML</h1>
<p><b>{_h(cfg.get('nome') or '')}</b><br><small>CNPJ {_h(', '.join(cfg.get('cnpjs') or []))}</small></p>
<p class="s">{texto}</p>{'<ul>' + probs + '</ul>' if probs else ''}
<p>Última rodada: {time.strftime('%d/%m/%Y %H:%M', time.localtime(agora))} · Último envio:
{_h(time.strftime('%d/%m/%Y %H:%M', time.localtime(ult))) if ult else 'nenhum'} ·
Aguardando envio: {estado.qtd_pendentes()}</p>
<h2>Notas (achadas / enviadas)</h2><table><tr><th>Mês</th><th>Tipo</th><th>Achadas</th><th>Enviadas</th></tr>
{meses or '<tr><td colspan="4">Nenhuma ainda</td></tr>'}</table>
<h2>Pastas vigiadas</h2><ul>{''.join(f'<li>{_h(p)}</li>' for p in pastas) or '<li>nenhuma</li>'}</ul>
<p><small>Roda sozinho de hora em hora. Envia só notas de venda autorizadas pela SEFAZ, sem alterar os arquivos.
Versão {VERSAO}.</small></p></body></html>"""
    destino = caminhos.situacao() / "situacao.html"
    tmp = destino.with_suffix(".tmp")
    tmp.write_text(corpo, encoding="utf-8")
    os.replace(tmp, destino)
    return str(destino)

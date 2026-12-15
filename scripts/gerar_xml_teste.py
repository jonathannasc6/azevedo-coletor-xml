"""Gera XML fictícios (CNPJ de teste 11.222.333/0001-81) para o teste automático no Windows.
Uso: python scripts/gerar_xml_teste.py <pasta> [quantidade]"""
import os
import sys
import time
from datetime import datetime
from pathlib import Path

CNPJ = "11222333000181"


def dv(b):
    soma, peso = 0, 2
    for c in reversed(b):
        soma += (ord(c) - 48) * peso
        peso = 2 if peso == 9 else peso + 1
    d = 11 - soma % 11
    return str(0 if d >= 10 else d)


pasta = Path(sys.argv[1])
pasta.mkdir(parents=True, exist_ok=True)
hoje = datetime.now()
for i in range(1, int(sys.argv[2] if len(sys.argv) > 2 else 3) + 1):
    mod = "65" if i % 2 == 0 else "55"
    b = f"53{hoje:%y%m}{CNPJ}{mod}001{i:09d}1{87654321:08d}"
    ch = b + dv(b)
    xml = (f'<?xml version="1.0" encoding="UTF-8"?><nfeProc xmlns="http://www.portalfiscal.inf.br/nfe" versao="4.00">'
           f'<NFe><infNFe Id="NFe{ch}" versao="4.00"><ide><tpAmb>1</tpAmb><dhEmi>{hoje:%Y-%m-%d}T10:00:00-03:00'
           f'</dhEmi></ide><emit><CNPJ>{CNPJ}</CNPJ></emit></infNFe></NFe><protNFe versao="4.00"><infProt>'
           f'<tpAmb>1</tpAmb><chNFe>{ch}</chNFe><cStat>100</cStat></infProt></protNFe></nfeProc>')
    arq = pasta / f"{ch}-procNFe.xml"
    arq.write_text(xml, encoding="utf-8")
    t = time.time() - 3600
    os.utime(arq, (t, t))
print(f"XML de teste gravados em {pasta}")

"""Confere se a chave privada (PEM) corresponde à chave pública embutida no coletor.
Uso: python scripts/conferir_chave.py <chave_privada.pem> [pacote.zip pacote.zip.sig]"""
import re
import sys
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

raiz = Path(__file__).resolve().parents[1]
hexa = re.search(r'CHAVE_PUBLICA = bytes\.fromhex\("([0-9a-f]{64})"\)',
                 (raiz / "coletor" / "atualizacao.py").read_text(encoding="utf-8")).group(1)
publica = Ed25519PublicKey.from_public_bytes(bytes.fromhex(hexa))
priv = serialization.load_pem_private_key(Path(sys.argv[1]).read_bytes(), None)
teste = b"conferencia da chave do Azevedo Coletor de XML"
publica.verify(priv.sign(teste), teste)
if len(sys.argv) == 4:
    publica.verify(Path(sys.argv[3]).read_bytes(), Path(sys.argv[2]).read_bytes())
    print("assinatura do pacote confere com a chave pública dos coletores")
print("CHAVE OK: a chave cadastrada é a mesma que os coletores instalados aceitam")

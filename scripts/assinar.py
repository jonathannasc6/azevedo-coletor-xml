"""Assina o pacote de atualização com a chave privada Ed25519 (arquivo PEM fora do repositório).
Uso: python scripts/assinar.py <pacote.zip> <chave_privada.pem>   → grava <pacote.zip>.sig"""
import sys
from pathlib import Path

from cryptography.hazmat.primitives import serialization

pacote, chave = Path(sys.argv[1]), Path(sys.argv[2])
priv = serialization.load_pem_private_key(chave.read_bytes(), None)
assinatura = priv.sign(pacote.read_bytes())
priv.public_key().verify(assinatura, pacote.read_bytes())
Path(str(pacote) + ".sig").write_bytes(assinatura)
print(f"{pacote.name}.sig gravado")

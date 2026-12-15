#!/usr/bin/env bash
# Monta o instalador e o pacote de atualização assinado.
# Uso: scripts/montar.sh <coletor-base-python-3.12-win64.zip> <pasta de saída> [chave_privada.pem]
set -euo pipefail
RAIZ="$(cd "$(dirname "$0")/.." && pwd)"
BASE="${1:?zip da base python}"
SAIDA="$(mkdir -p "${2:?pasta de saída}" && cd "$2" && pwd)"
CHAVE="${3:-${AZCOL_CHAVE_PRIVADA:-}}"
VER="$(sed -n 's/^VERSAO = "\(.*\)"/\1/p' "$RAIZ/coletor/__init__.py")"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
unzip -q "$BASE" -d "$TMP"
test -f "$TMP/python/pythonw.exe"
git -C "$RAIZ" archive HEAD coletor instalador | tar -x -C "$TMP"      # só o que está no git
find "$TMP" -name __pycache__ -prune -exec rm -rf {} +
mkdir -p "$TMP/dist"
(cd "$TMP/instalador" && makensis -V2 -DVER="$VER" -DSRC="$TMP" setup.nsi)
cp "$TMP/dist/AzevedoColetorXML-Setup-$VER.exe" "$SAIDA/"
(cd "$TMP" && rm -f "$SAIDA/coletor-app-$VER.zip" && zip -qrX "$SAIDA/coletor-app-$VER.zip" coletor)
if [ -n "$CHAVE" ]; then
  python3 "$RAIZ/scripts/assinar.py" "$SAIDA/coletor-app-$VER.zip" "$CHAVE"
fi
(cd "$SAIDA" && sha256sum "AzevedoColetorXML-Setup-$VER.exe" "coletor-app-$VER.zip" > "SHA256-$VER.txt")
ls -la "$SAIDA"

"""Memória do coletor (SQLite em dados\\estado.db): arquivos já lidos, notas achadas e lotes enviados.

O conteúdo da nota fica guardado só até o envio dar certo (depois vira NULL), para que um arquivo apagado ou
movido pelo emissor antes do envio não se perca."""
from __future__ import annotations

import sqlite3
import time
from pathlib import Path

ESQUEMA = """
CREATE TABLE IF NOT EXISTS arquivos (caminho TEXT PRIMARY KEY, tamanho INTEGER, mtime REAL, visto_em REAL);
CREATE TABLE IF NOT EXISTS docs (ident TEXT PRIMARY KEY, tipo TEXT, chave TEXT, data TEXT, nome TEXT, sha256 TEXT,
    conteudo BLOB, achado_em REAL, enviado_em REAL, lote INTEGER);
CREATE INDEX IF NOT EXISTS docs_pend ON docs (enviado_em, achado_em);
CREATE TABLE IF NOT EXISTS lotes (id INTEGER PRIMARY KEY AUTOINCREMENT, em REAL, qtd INTEGER, bytes INTEGER,
    ok INTEGER, erro TEXT);
CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT);
"""


class Estado:
    def __init__(self, caminho: Path | str):
        self.c = sqlite3.connect(str(caminho), timeout=60)
        self.c.execute("PRAGMA journal_mode=WAL")
        self.c.executescript(ESQUEMA)
        self.c.commit()

    def fechar(self) -> None:
        self.c.commit()
        self.c.close()

    def commit(self) -> None:
        self.c.commit()

    # ------------------------------------------------------------ arquivos
    def arquivo_mudou(self, caminho: str, tamanho: int, mtime: float) -> bool:
        r = self.c.execute("SELECT tamanho, mtime FROM arquivos WHERE caminho=?", (caminho,)).fetchone()
        return r is None or r[0] != tamanho or abs((r[1] or 0) - mtime) > 1e-3

    def marcar_arquivo(self, caminho: str, tamanho: int, mtime: float) -> None:
        self.c.execute("INSERT INTO arquivos (caminho, tamanho, mtime, visto_em) VALUES (?,?,?,?) "
                       "ON CONFLICT(caminho) DO UPDATE SET tamanho=excluded.tamanho, mtime=excluded.mtime, "
                       "visto_em=excluded.visto_em", (caminho, tamanho, mtime, time.time()))

    # ------------------------------------------------------------ notas
    def novo_doc(self, doc) -> bool:
        cur = self.c.execute(
            "INSERT OR IGNORE INTO docs (ident, tipo, chave, data, nome, sha256, conteudo, achado_em) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (doc.ident, doc.tipo, doc.chave, doc.data, doc.nome, doc.sha256, doc.conteudo, time.time()))
        return cur.rowcount == 1

    def pendentes(self, limite: int = 2000) -> list[tuple[str, str, bytes]]:
        return self.c.execute("SELECT ident, nome, conteudo FROM docs WHERE enviado_em IS NULL "
                              "ORDER BY achado_em LIMIT ?", (limite,)).fetchall()

    def qtd_pendentes(self) -> int:
        return self.c.execute("SELECT COUNT(*) FROM docs WHERE enviado_em IS NULL").fetchone()[0]

    def novo_lote(self) -> int:
        cur = self.c.execute("INSERT INTO lotes (em, qtd, bytes, ok) VALUES (?,0,0,0)", (time.time(),))
        return cur.lastrowid

    def fechar_lote(self, lote: int, idents: list[str], nbytes: int, ok: bool, erro: str = "") -> None:
        self.c.execute("UPDATE lotes SET qtd=?, bytes=?, ok=?, erro=? WHERE id=?",
                       (len(idents), nbytes, 1 if ok else 0, erro[:500], lote))
        if ok:
            agora = time.time()
            self.c.executemany("UPDATE docs SET enviado_em=?, lote=?, conteudo=NULL WHERE ident=?",
                               [(agora, lote, i) for i in idents])
        self.c.commit()

    def resumo_meses(self, meses: int = 3) -> list[tuple[str, str, int, int]]:
        """(AAAA-MM, tipo, achadas, enviadas) dos últimos meses."""
        return self.c.execute(
            "SELECT substr(data,1,7) m, tipo, COUNT(*), SUM(enviado_em IS NOT NULL) FROM docs "
            "WHERE data <> '' GROUP BY m, tipo ORDER BY m DESC, tipo LIMIT ?", (meses * 3,)).fetchall()

    def ultimo_achado(self) -> float | None:
        return self.c.execute("SELECT MAX(achado_em) FROM docs").fetchone()[0]

    def ultimo_envio_ok(self) -> float | None:
        return self.c.execute("SELECT MAX(em) FROM lotes WHERE ok=1").fetchone()[0]

    def ultimo_erro_envio(self) -> tuple[float, str] | None:
        r = self.c.execute("SELECT em, erro FROM lotes WHERE ok=0 ORDER BY id DESC LIMIT 1").fetchone()
        return (r[0], r[1]) if r else None

    # ------------------------------------------------------------ meta
    def get(self, k: str, padrao: str | None = None) -> str | None:
        r = self.c.execute("SELECT v FROM meta WHERE k=?", (k,)).fetchone()
        return r[0] if r else padrao

    def set(self, k: str, v: str) -> None:
        self.c.execute("INSERT INTO meta (k, v) VALUES (?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (k, v))
        self.c.commit()

    def getf(self, k: str) -> float:
        try:
            return float(self.get(k) or 0)
        except ValueError:
            return 0.0

"""Testes do coletor com XML sintéticos (nenhum dado real de cliente)."""
from __future__ import annotations

import io
import json
import os
import shutil
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
import zipfile
from email import message_from_bytes
from email.policy import default as politica
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
os.environ["AZCOL_TESTE"] = "1"

from coletor import VERSAO, atualizacao, config, descoberta, envio, nfe, sinal, tarefa, varredura  # noqa: E402
from coletor.estado import Estado  # noqa: E402

CNPJ = "11222333000181"          # CNPJ fictício com DV válido
OUTRO = "11444777000161"


def dv(base43: str) -> str:
    soma, peso = 0, 2
    for c in reversed(base43):
        soma += (ord(c) - 48) * peso
        peso = 2 if peso == 9 else peso + 1
    d = 11 - soma % 11
    return str(0 if d >= 10 else d)


def chave(cnpj=CNPJ, mod="55", nnf=1, aamm="2611"):
    b = f"53{aamm}{cnpj}{mod}001{nnf:09d}1{12345678:08d}"
    return b + dv(b)


def nfeproc(ch, emit=CNPJ, amb="1", cstat="100", dh="2026-11-25T10:00:00-03:00", ch_prot=None):
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<nfeProc xmlns="http://www.portalfiscal.inf.br/nfe" versao="4.00"><NFe><infNFe Id="NFe{ch}" versao="4.00">
<ide><tpAmb>{amb}</tpAmb><dhEmi>{dh}</dhEmi></ide><emit><CNPJ>{emit}</CNPJ></emit></infNFe></NFe>
<protNFe versao="4.00"><infProt><tpAmb>{amb}</tpAmb><chNFe>{ch_prot or ch}</chNFe><cStat>{cstat}</cStat></infProt></protNFe>
</nfeProc>""".encode()


def evento(ch, tp="110111", cstat="135", amb="1"):
    return f"""<procEventoNFe xmlns="http://www.portalfiscal.inf.br/nfe" versao="1.00"><evento versao="1.00">
<infEvento Id="ID{tp}{ch}01"><tpAmb>{amb}</tpAmb><chNFe>{ch}</chNFe><dhEvento>2026-11-26T10:00:00-03:00</dhEvento>
<tpEvento>{tp}</tpEvento><nSeqEvento>1</nSeqEvento></infEvento></evento>
<retEvento versao="1.00"><infEvento><cStat>{cstat}</cStat></infEvento></retEvento></procEventoNFe>""".encode()


@pytest.fixture
def base(tmp_path, monkeypatch):
    monkeypatch.setenv("AZCOL_BASE", str(tmp_path / "pd"))
    return tmp_path


class SmtpFalso:
    enviados: list = []
    falhar = False

    def __init__(self, host, porta):
        self.host = host

    def login(self, u, s):
        assert s == "senhaapp"

    def send_message(self, m):
        if SmtpFalso.falhar:
            raise OSError("caiu")
        SmtpFalso.enviados.append(m)

    def quit(self):
        pass


@pytest.fixture
def smtp():
    SmtpFalso.enviados = []
    SmtpFalso.falhar = False
    return SmtpFalso


# ------------------------------------------------------------------ chave, CNPJ, classificação
def test_chave_real_publica_formato_e_cnpj():
    assert nfe.chave_valida(chave())
    assert not nfe.chave_valida(chave()[:-1] + str((int(chave()[-1]) + 1) % 10))
    assert nfe.cnpj_valido(CNPJ) and nfe.cnpj_valido(OUTRO)
    assert nfe.cnpj_valido("12ABC34501DE35")                 # exemplo oficial de CNPJ alfanumérico
    assert not nfe.cnpj_valido("11111111111111")
    assert nfe.chave_valida(chave(cnpj="12ABC34501DE35"))


def test_classifica_nfe_nfce_e_eventos():
    d = nfe.classificar(nfeproc(chave()), {CNPJ})
    assert (d.tipo, d.data, d.nome) == ("NFE", "2026-11-25", f"{chave()}-procNFe.xml")
    assert d.conteudo == nfeproc(chave())                    # sem alteração
    assert nfe.classificar(nfeproc(chave(mod="65")), {CNPJ}).tipo == "NFCE"
    assert nfe.classificar(nfeproc(chave(), cstat="150"), {CNPJ}).tipo == "NFE"
    ev = nfe.classificar(evento(chave()), {CNPJ})
    assert ev.tipo == "EVENTO" and ev.ident == f"EVT:{chave()}:110111:1"
    casos = [
        (nfeproc(chave(), amb="2"), "homologação"),
        (nfeproc(chave(cnpj=OUTRO), emit=OUTRO), "outro CNPJ"),
        (nfeproc(chave(), cstat="110"), "sem autorização"),
        (nfeproc(chave(), ch_prot=chave(nnf=2)), "sem autorização"),
        (nfeproc(chave()).replace(b"<nfeProc", b"<!DOCTYPE x><nfeProc"), "DOCTYPE"),
        (b"<NFe xmlns='http://www.portalfiscal.inf.br/nfe'><infNFe/></NFe>", "sem protocolo"),
        (b"<CompNfse/>", "não é NF-e"),
        (evento(chave(cnpj=OUTRO)), "outro CNPJ"),
        (evento(chave(), cstat="573"), "não registrado"),
        (nfeproc(chave())[:-20], "ilegível"),
    ]
    for dados, motivo in casos:
        with pytest.raises(nfe.Ignorado, match=motivo):
            nfe.classificar(dados, {CNPJ})
    with pytest.raises(nfe.Ignorado, match="anterior"):
        nfe.classificar(nfeproc(chave()), {CNPJ}, desde="2026-12-01")


# ------------------------------------------------------------------ leitura e descoberta
def _velho(p: Path):
    t = time.time() - 3600
    os.utime(p, (t, t))


def test_varredura_xml_zip_recente_e_repetido(base):
    pasta = base / "Emissor" / "XML" / "2026" / "11"
    pasta.mkdir(parents=True)
    (pasta / "a.xml").write_bytes(nfeproc(chave(nnf=1)))
    (pasta / "outro.xml").write_bytes(nfeproc(chave(cnpj=OUTRO, nnf=9), emit=OUTRO))
    with zipfile.ZipFile(pasta / "lote.zip", "w") as z:
        z.writestr("b.xml", nfeproc(chave(nnf=2, mod="65")))
        z.writestr("c.xml", evento(chave(nnf=1)))
    for p in pasta.iterdir():
        _velho(p)
    (pasta / "gravando.xml").write_bytes(nfeproc(chave(nnf=3)))       # mexido agora: fica para depois
    est = Estado(base / "e.db")
    st = varredura.varrer([str(base / "Emissor")], est, {CNPJ}, "2026-10-01")
    assert dict(st["novos"]) == {"NFE": 1, "NFCE": 1, "EVENTO": 1}
    assert st["ignorados"]["emitida por outro CNPJ"] == 1
    assert est.qtd_pendentes() == 3
    st2 = varredura.varrer([str(base / "Emissor")], est, {CNPJ}, "2026-10-01")
    assert st2["arquivos"] == 0                                         # nada mudou
    _velho(pasta / "gravando.xml")
    st3 = varredura.varrer([str(base / "Emissor")], est, {CNPJ}, "2026-10-01")
    assert dict(st3["novos"]) == {"NFE": 1}
    st4 = varredura.varrer([str(base / "sumiu")], est, {CNPJ}, None)
    assert st4["pastas_sumidas"] == [str(base / "sumiu")]


def test_descoberta_sobe_acima_das_pastas_de_data(base):
    disco = base / "disco"
    alvo = disco / "Programas" / "Emissor" / "NFe" / "Autorizadas" / "2026-11"
    alvo.mkdir(parents=True)
    (alvo / "x.xml").write_bytes(nfeproc(chave()))
    outra = disco / "Downloads"
    outra.mkdir()
    (outra / "compra.xml").write_bytes(nfeproc(chave(cnpj=OUTRO), emit=OUTRO))
    (disco / "Windows" / "x").mkdir(parents=True)
    (disco / "Windows" / "x" / "y.xml").write_bytes(nfeproc(chave(nnf=5)))   # pasta do sistema: não entra
    res = descoberta.descobrir({CNPJ}, discos=[str(disco)])
    assert res["pastas"] == [str(disco / "Programas" / "Emissor" / "NFe" / "Autorizadas")]
    assert descoberta.raiz_da_arvore(os.sep.join(["", "x", "XML", "2026", "12", "Enviadas"])) == os.sep.join(
        ["", "x", "XML"])
    assert descoberta.parece_data("Dezembro") and descoberta.parece_data("202612") and not descoberta.parece_data(
        "Emissor")
    n = os.path.normpath
    assert descoberta.juntar(["/a/b", "/a", "/c"]) == [n("/a"), n("/c")]


# ------------------------------------------------------------------ envio
def _cfg():
    return {**config.PADRAO, "nome": "Empresa Teste", "cnpjs": [CNPJ], "remetente": "coletor@exemplo.com",
            "destino": "captura@exemplo.com", "aviso": "avisos@exemplo.com"}


def test_envio_em_lotes_e_falha(base, smtp, monkeypatch):
    est = Estado(base / "e.db")
    for i in range(1, 6):
        est.novo_doc(nfe.classificar(nfeproc(chave(nnf=i)), {CNPJ}))
    smtp.falhar = True
    r = envio.enviar_pendentes(est, _cfg(), "senhaapp", fabrica=smtp)
    assert r["erro"] and est.qtd_pendentes() == 5
    smtp.falhar = False
    monkeypatch.setattr(envio, "MAX_POR_LOTE", 3)
    r = envio.enviar_pendentes(est, _cfg(), "senhaapp", fabrica=smtp)
    assert (r["lotes"], r["notas"], est.qtd_pendentes()) == (2, 5, 0)
    m = smtp.enviados[0]
    assert m["To"] == "captura@exemplo.com" and CNPJ in m["Subject"]
    anexo = next(m.iter_attachments())
    with zipfile.ZipFile(io.BytesIO(anexo.get_content())) as z:
        assert sorted(z.namelist())[0] == f"{chave(nnf=1)}-procNFe.xml"
        assert z.read(f"{chave(nnf=1)}-procNFe.xml") == nfeproc(chave(nnf=1))
    assert est.c.execute("SELECT COUNT(*) FROM docs WHERE conteudo IS NOT NULL").fetchone()[0] == 0
    assert envio.enviar_pendentes(est, _cfg(), "senhaapp", fabrica=smtp)["lotes"] == 0


def test_sinal_de_vida_e_avisos_uma_vez_por_dia(base, smtp):
    est = Estado(base / "e.db")
    agora = time.time()
    f = sinal.rodar(est, _cfg(), "senhaapp", [], ["C:\\sumiu"], agora=agora, fabrica=smtp)
    assert f["sinal"] and set(f["avisos"]) == {"sem_pasta", "pasta_sumiu"}
    para = [m["To"] for m in smtp.enviados]
    assert para.count("avisos@exemplo.com") == 2 and "captura@exemplo.com" in para
    f2 = sinal.rodar(est, _cfg(), "senhaapp", [], ["C:\\sumiu"], agora=agora + 3600, fabrica=smtp)
    assert not f2["sinal"] and not f2["avisos"]


# ------------------------------------------------------------------ configuração
def test_configurar_pelo_arquivo_do_instalador(base):
    arq = base / "cfg.txt"
    arq.write_text("nome=Empresa X\ncnpjs=11.222.333/0001-81; 11444777000161\nremetente=a@b.com\n"
                   "destino=c@d.com\naviso=\nsenha=abcd efgh ijkl mnop\ndesde=01/11/2026\n", encoding="utf-8")
    cfg = config.configurar(str(arq))
    assert cfg["cnpjs"] == [CNPJ, OUTRO] and cfg["desde"] == "2026-11-01"
    assert not arq.exists()
    assert config.senha() == "abcdefghijklmnop"
    assert b"abcd" not in (base / "pd" / "dados" / "senha.bin").read_bytes()
    arq.write_text("cnpjs=11222333000182\nremetente=a@b.com\ndestino=c@d.com\n", encoding="utf-8")
    with pytest.raises(config.ErroConfig, match="CNPJ inválido"):
        config.configurar(str(arq))
    assert not arq.exists()
    assert config.inicio_padrao(__import__("datetime").date(2027, 1, 15)) == "2026-12-01"


def test_xml_da_tarefa_agendada():
    x = tarefa.xml_tarefa(r"C:\Program Files\AzevedoColetor")
    raiz = ET.fromstring(x.encode("utf-16"))
    ns = "{http://schemas.microsoft.com/windows/2004/02/mit/task}"
    assert raiz.find(f"{ns}Principals/{ns}Principal/{ns}UserId").text == "S-1-5-18"
    assert raiz.find(f"{ns}Settings/{ns}DisallowStartIfOnBatteries").text == "false"
    assert "pythonw.exe" in raiz.find(f"{ns}Actions/{ns}Exec/{ns}Command").text


# ------------------------------------------------------------------ atualização
def _chave_privada():
    caminho = os.environ.get("AZCOL_CHAVE_PRIVADA")
    if not caminho or not os.path.exists(caminho):
        pytest.skip("chave privada de assinatura não disponível aqui")
    from cryptography.hazmat.primitives import serialization
    return serialization.load_pem_private_key(Path(caminho).read_bytes(), None)


def _pacote(versao: str, extra: dict | None = None) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for p in (RAIZ / "coletor").glob("*.py"):
            texto = p.read_text(encoding="utf-8")
            if p.name == "__init__.py":
                texto = texto.replace(f'VERSAO = "{VERSAO}"', f'VERSAO = "{versao}"')
            z.writestr(f"coletor/{p.name}", texto)
        for k, v in (extra or {}).items():
            z.writestr(k, v)
    return buf.getvalue()


def _baixar_falso(versao, pacote, assinatura):
    def baixar(url, limite=0):
        assert url.startswith("https://raw.githubusercontent.com/jonathannasc6/azevedo-coletor-xml/atualizacoes/")
        if url.endswith("/ultima.json"):
            return json.dumps({"versao": versao, "pacote": f"coletor-app-{versao}.zip",
                               "assinatura": f"coletor-app-{versao}.zip.sig"}).encode()
        return pacote if url.endswith(".zip") else assinatura
    return baixar


def test_atualizacao_assinada(base):
    priv = _chave_privada()
    est = Estado(base / "e.db")
    pkg = _pacote("9.9.9")
    baixar = _baixar_falso("9.9.9", pkg, priv.sign(pkg))
    assert atualizacao.verificar(est, _cfg(), baixar=baixar) == "9.9.9"
    app = base / "pd" / "app"
    assert (app / "atual.txt").read_text() == "9.9.9" and (app / "9.9.9" / "coletor" / "__main__.py").exists()
    assert atualizacao.verificar(est, _cfg(), baixar=baixar) == ""          # só 1 vez por dia
    # assinatura de outro pacote, versão trocada e caminho malicioso: recusados
    for ruim, sig, msg in [(pkg, priv.sign(b"outro"), "assinatura"),
                           (_pacote("9.9.8"), None, "versão"),
                           (_pacote("9.9.10", {"../fora.txt": "x"}), None, "caminho")]:
        ver = "9.9.10" if "fora" in str(zipfile.ZipFile(io.BytesIO(ruim)).namelist()) else "9.9.10"
        b = _baixar_falso(ver, ruim, sig or priv.sign(ruim))
        with pytest.raises(atualizacao.ErroAtualizacao, match=msg):
            atualizacao.verificar(est, _cfg(), baixar=b, forcar=True)
    assert (app / "atual.txt").read_text() == "9.9.9"


def test_lancador_volta_quando_a_versao_nova_quebra(base):
    inst = base / "inst"
    (inst / "app").mkdir(parents=True)
    shutil.copy(RAIZ / "instalador" / "iniciar.py", inst / "iniciar.py")
    shutil.copytree(RAIZ / "coletor", inst / "app" / "coletor")
    app = base / "pd" / "app"
    (app / "9.0.0" / "coletor").mkdir(parents=True)
    (app / "9.0.0" / "coletor" / "__init__.py").write_text('VERSAO = "9.0.0"\nraise ImportError("quebrada")\n')
    (app / "atual.txt").write_text("9.0.0")
    env = {**os.environ, "AZCOL_BASE": str(base / "pd")}
    r = subprocess.run([sys.executable, "-I", str(inst / "iniciar.py"), "--versao"], capture_output=True,
                       text=True, env=env, timeout=60)
    assert r.returncode == 0 and r.stdout.strip() == VERSAO
    info = json.loads((app / "rollback.json").read_text())
    assert info["versao"] == "9.0.0" and info["voltou_para"] == VERSAO
    assert not (app / "atual.txt").exists()


# ------------------------------------------------------------------ rodada completa
def test_rodada_completa(base, smtp):
    from coletor import __main__ as principal
    disco = base / "disco"
    pasta = disco / "PDV" / "NFCe" / "202611"
    pasta.mkdir(parents=True)
    for i in range(1, 4):
        (pasta / f"{i}.xml").write_bytes(nfeproc(chave(mod="65", nnf=i)))
        _velho(pasta / f"{i}.xml")
    arq = base / "cfg.txt"
    arq.write_text(f"nome=Loja\ncnpjs={CNPJ}\nremetente=coletor@exemplo.com\ndestino=captura@exemplo.com\n"
                   "aviso=avisos@exemplo.com\nsenha=senhaapp\ndesde=01/11/2026\nrepo=\n", encoding="utf-8")
    assert principal.configurar(str(arq)) == 0
    cfg = config.carregar()
    cfg["repo"] = ""
    config.salvar(cfg)
    assert principal.rodar(fabrica=smtp, discos=[str(disco)]) == 0
    assuntos = [m["Subject"] for m in smtp.enviados]
    assert any("lote" in a and "3 XML" in a for a in assuntos) and any("sinal de vida" in a for a in assuntos)
    html = (base / "pd" / "situacao" / "situacao.html").read_text(encoding="utf-8")
    assert "Funcionando" in html and str(disco / "PDV" / "NFCe") in html
    n = len(smtp.enviados)
    assert principal.rodar(fabrica=smtp, discos=[str(disco)], agora=time.time() + 60) == 0
    assert len(smtp.enviados) == n                                       # nada novo, nada repetido
    msg = message_from_bytes(bytes(smtp.enviados[0]), policy=politica)
    assert msg["From"] == "coletor@exemplo.com"


# ------------------------------------------------------------------ só no Windows (rodam no CI)
@pytest.mark.skipif(sys.platform != "win32", reason="DPAPI só existe no Windows")
def test_dpapi_de_verdade(monkeypatch):
    monkeypatch.delenv("AZCOL_TESTE", raising=False)
    from coletor import dpapi
    c = dpapi.proteger(b"abcdefghijklmnop")
    assert b"abcdefgh" not in c and dpapi.abrir(c) == b"abcdefghijklmnop"


@pytest.mark.skipif(sys.platform != "win32", reason="trava do Windows")
def test_trava_impede_duas_rodadas(tmp_path):
    from coletor.trava import Ocupado, Trava
    with Trava(tmp_path / "x.lock"):
        with pytest.raises(Ocupado):
            with Trava(tmp_path / "x.lock"):
                pass
    with Trava(tmp_path / "x.lock"):
        pass

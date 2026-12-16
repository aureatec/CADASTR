import io
import os
import tempfile

os.environ["PASTA_DADOS"] = tempfile.mkdtemp()

from fastapi.testclient import TestClient  # noqa: E402
from PIL import Image  # noqa: E402

from app import util  # noqa: E402
from app.main import app  # noqa: E402

CPF_OK = "52998224725"  # CPF de teste com dígitos válidos


def jpg():
    b = io.BytesIO()
    Image.new("RGB", (1200, 1600), (120, 90, 60)).save(b, "JPEG")
    return b.getvalue()


def test_cpf_e_placa():
    assert util.cpf_valido(CPF_OK) and util.cpf_valido("529.982.247-25")
    assert not util.cpf_valido("52998224724") and not util.cpf_valido("11111111111")
    assert util.placa_valida("abc-1d23") and util.placa_valida("ABC1234") and not util.placa_valida("AB12345")


def test_fluxo_completo():
    c = TestClient(app)
    assert c.get("/", follow_redirects=False).headers["location"] == "/primeiro-acesso"
    r = c.post("/primeiro-acesso", data={"nome": "Ana Admin", "login": "ana", "senha": "senha-forte-1"})
    assert r.status_code == 200 and "Novo condomínio" in r.text

    # condomínio + unidades em lote
    r = c.post("/condominios/salvar", data={"nome": "Residencial Austa", "tipo": "residencial", "cidade": "São Paulo", "uf": "sp"})
    assert "Residencial Austa" in r.text
    cid = int(str(r.url).rstrip("/").split("/")[-1])
    r = c.post(f"/condominios/{cid}/unidades", data={"bloco": "A", "numeros": "101-104, 201", "tipo": "apartamento", "vagas": "1"})
    assert "5 unidade(s) adicionada(s)" in r.text
    r = c.post(f"/condominios/{cid}/unidades", data={"bloco": "A", "numeros": "101", "tipo": "apartamento"})
    assert "Nenhuma unidade nova" in r.text

    from app.db import Sessao, Unidade
    with Sessao() as s:
        un = s.query(Unidade).filter_by(condominio_id=cid, numero="101").one().id

    # pessoa: erros de validação (CPF inválido, sem foto, sem consentimento)
    r = c.post("/pessoas/salvar", data={"condominio_id": cid, "cpf": "123", "tipo": "morador", "nome": "Joao"})
    assert "CPF inválido" in r.text and "foto do rosto" in r.text and "consentimento" in r.text

    # pessoa válida
    r = c.post("/pessoas/salvar", data={"condominio_id": cid, "cpf": "529.982.247-25", "tipo": "morador", "nome": "João da Silva",
                                        "unidade_id": un, "telefone": "11999998888", "consentimento": "1"},
               files={"foto_rosto": ("r.jpg", jpg(), "image/jpeg")})
    assert "João da Silva salvo" in r.text
    pid = int(str(r.url).rstrip("/").split("/")[-1])

    # CPF repetido no mesmo condomínio
    r = c.post("/pessoas/salvar", data={"condominio_id": cid, "cpf": CPF_OK, "tipo": "morador", "nome": "Outro Nome",
                                        "unidade_id": un, "consentimento": "1"}, files={"foto_rosto": ("r.jpg", jpg(), "image/jpeg")})
    assert "já está cadastrado" in r.text

    # prestador exige crachá
    r = c.post("/pessoas/salvar", data={"condominio_id": cid, "cpf": "11144477735", "tipo": "prestador", "nome": "Carlos Eletricista",
                                        "consentimento": "1"}, files={"foto_rosto": ("r.jpg", jpg(), "image/jpeg")})
    assert "crachá é obrigatória" in r.text

    # foto fica reduzida a 800 px e só abre logado
    from app.db import Pessoa
    with Sessao() as s:
        foto = s.get(Pessoa, pid).foto_rosto
    r = c.get(f"/fotos/{foto}")
    assert r.status_code == 200 and max(Image.open(io.BytesIO(r.content)).size) == 800

    # veículo
    r = c.post(f"/pessoas/{pid}/veiculos", data={"placa": "abc-1d23", "marca": "Fiat", "modelo": "Argo", "cor": "Prata"})
    assert "Veículo ABC1D23 adicionado" in r.text
    r = c.post(f"/pessoas/{pid}/veiculos", data={"placa": "ABC1D23"})
    assert "já está cadastrada" in r.text
    assert "João da Silva" in c.get(f"/pessoas?condominio={cid}&q=ABC1D").text

    # API de CPF: já cadastrado aqui / reaproveita de outro condomínio
    assert c.get(f"/api/cpf/{CPF_OK}?condominio={cid}").json()["ja_cadastrado"]["id"] == pid
    r = c.post("/condominios/salvar", data={"nome": "Edifício Comercial Centro", "tipo": "comercial"})
    cid2 = int(str(r.url).rstrip("/").split("/")[-1])
    j = c.get(f"/api/cpf/{CPF_OK}?condominio={cid2}").json()
    assert j["encontrado"]["nome"] == "João da Silva"
    assert c.get(f"/api/cpf/12345678900?condominio={cid}").json() == {"valido": False}

    # equipamento + teste de conexão (sem resposta)
    r = c.post("/equipamentos/salvar", data={"condominio_id": cid, "nome": "Facial portão social", "tipo": "facial",
                                             "fabricante": "Hikvision", "ip": "127.0.0.1", "porta": "1", "senha": "segredo"})
    assert "Facial portão social salvo" in r.text and "segredo" not in r.text
    from app.db import Equipamento
    with Sessao() as s:
        eid = s.query(Equipamento).one().id
    r = c.post(f"/equipamentos/{eid}/testar")
    assert "não respondeu" in r.text
    assert "segredo" not in c.get(f"/equipamentos/{eid}").text

    # perfil portaria não vê equipamentos nem usuários
    c.post("/usuarios/salvar", data={"nome": "Paulo Portaria", "login": "paulo", "senha": "portaria-123", "perfil": "portaria"})
    c.get("/sair")
    r = c.post("/entrar", data={"login": "paulo", "senha": "errada"})
    assert "incorretos" in r.text
    r = c.post("/entrar", data={"login": "PAULO", "senha": "portaria-123"})
    assert r.status_code == 200 and "Pessoas" in r.text
    assert c.get("/equipamentos").status_code == 403
    assert c.get("/usuarios").status_code == 403
    assert c.get("/condominios").status_code == 403

    # sem login, foto não abre
    c.get("/sair")
    assert c.get(f"/fotos/{foto}", follow_redirects=False).status_code == 303

"""Sistema de condomínios — painel web (fase 1: condomínios, pessoas e equipamentos)."""
import os
import secrets
import socket
from datetime import datetime
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from starlette.datastructures import UploadFile
from starlette.middleware.sessions import SessionMiddleware

from . import util
from .db import (PASTA_DADOS, PASTA_FOTOS, Condominio, Equipamento, Pessoa, Sessao, Unidade, Usuario,
                 Veiculo, criar_tabelas)

AQUI = Path(__file__).resolve().parent

PERFIS = {"admin": "Administrador", "gerente": "Gerente / síndico", "portaria": "Portaria"}
TIPOS_CONDOMINIO = {"residencial": "Residencial", "comercial": "Comercial"}
TIPOS_UNIDADE = {"apartamento": "Apartamento", "casa": "Casa", "sala": "Sala", "loja": "Loja"}
TIPOS_PESSOA = {
    "proprietario": "Proprietário", "morador": "Morador", "inquilino": "Inquilino",
    "ocupante": "Ocupante de sala", "funcionario": "Funcionário do condomínio",
    "prestador": "Prestador de serviço", "visitante": "Visitante",
}
PRECISA_UNIDADE = {"proprietario", "morador", "inquilino", "ocupante", "visitante"}
PRECISA_CRACHA = {"funcionario", "prestador"}
TIPOS_EQUIPAMENTO = {
    "facial": "Leitor facial", "lpr": "Câmera LPR (placas)", "tag": "Antena de tag veicular",
    "controladora": "Controladora de acesso", "gravador": "Gravador (DVR/NVR)", "camera": "Câmera",
}
FABRICANTES = ["Hikvision", "Control iD", "Intelbras", "Alphadigi", "Outro"]
PORTA_PADRAO = {"facial": 80, "lpr": 80, "tag": 80, "controladora": 80, "gravador": 554, "camera": 554}
SENTIDOS = {"entrada": "Entrada", "saida": "Saída", "ambos": "Entrada e saída"}

# Quem pode fazer o quê
PODE = {
    "usuarios": {"admin"},
    "editar_condominio": {"admin", "gerente"},
    "criar_condominio": {"admin"},
    "pessoas": {"admin", "gerente", "portaria"},
    "ver_equipamentos": {"admin", "gerente"},
    "editar_equipamentos": {"admin"},
}


def _segredo():
    if os.environ.get("SEGREDO"):
        return os.environ["SEGREDO"]
    arq = PASTA_DADOS / "segredo.txt"
    if not arq.exists():
        arq.write_text(secrets.token_hex(32))
    return arq.read_text().strip()


criar_tabelas()
app = FastAPI(title="Sistema de condomínios", docs_url=None, redoc_url=None)
app.add_middleware(SessionMiddleware, secret_key=_segredo(), same_site="lax", max_age=60 * 60 * 12,
                   https_only=os.environ.get("HTTPS") == "1")
app.mount("/static", StaticFiles(directory=AQUI / "static"), name="static")
templates = Jinja2Templates(directory=AQUI / "templates")
templates.env.globals.update(PERFIS=PERFIS, TIPOS_CONDOMINIO=TIPOS_CONDOMINIO, TIPOS_UNIDADE=TIPOS_UNIDADE,
                             TIPOS_PESSOA=TIPOS_PESSOA, TIPOS_EQUIPAMENTO=TIPOS_EQUIPAMENTO,
                             FABRICANTES=FABRICANTES, SENTIDOS=SENTIDOS, PODE=PODE,
                             PRECISA_UNIDADE=PRECISA_UNIDADE, PRECISA_CRACHA=PRECISA_CRACHA,
                             cpf_mascarado=util.cpf_mascarado, formatar_cpf=util.formatar_cpf)


# ------------------------------------------------------------------ apoio
class Redirecionar(Exception):
    def __init__(self, url):
        self.url = url


@app.exception_handler(Redirecionar)
async def _redirecionar(request, exc):
    return RedirectResponse(exc.url, status_code=303)


def banco():
    s = Sessao()
    try:
        yield s
    finally:
        s.close()


def usuario_logado(request: Request, db=Depends(banco)) -> Usuario:
    uid = request.session.get("uid")
    u = db.get(Usuario, uid) if uid else None
    if not u or not u.ativo:
        if not db.scalar(select(func.count(Usuario.id))):
            raise Redirecionar("/primeiro-acesso")
        raise Redirecionar("/entrar")
    return u


def exigir(u: Usuario, acao: str):
    if u.perfil not in PODE[acao]:
        raise HTTPException(403, "Seu perfil não tem permissão para isso.")


def avisar(request: Request, texto: str, tipo="ok"):
    request.session.setdefault("avisos", []).append([tipo, texto])


def tela(request: Request, nome: str, u: Usuario | None = None, **ctx):
    avisos = request.session.pop("avisos", [])
    return templates.TemplateResponse(request, nome, {"u": u, "avisos": avisos, **ctx})


def condominios_do_menu(db):
    return db.scalars(select(Condominio).where(Condominio.ativo).order_by(Condominio.nome)).all()


def condominio_escolhido(request: Request, db, obrigatorio=True) -> Condominio | None:
    """O condomínio vem da URL (?condominio=) ou do último escolhido."""
    cid = request.query_params.get("condominio") or request.session.get("condominio")
    c = db.get(Condominio, int(cid)) if cid and str(cid).isdigit() else None
    if c:
        request.session["condominio"] = c.id
    elif obrigatorio:
        primeiro = db.scalar(select(Condominio).where(Condominio.ativo).order_by(Condominio.nome))
        if primeiro:
            request.session["condominio"] = primeiro.id
            return primeiro
    return c


def texto(form, campo, limite=250):
    return (form.get(campo) or "").strip()[:limite]


async def foto_do_form(form, campo):
    arq = form.get(campo)
    if isinstance(arq, UploadFile) and arq.filename:
        conteudo = await arq.read()
        if conteudo:
            return util.salvar_foto(conteudo)
    return None


# ------------------------------------------------------------------ acesso
@app.get("/", include_in_schema=False)
def inicio(u=Depends(usuario_logado)):
    return RedirectResponse("/condominios" if u.perfil != "portaria" else "/pessoas", 303)


@app.get("/primeiro-acesso", response_class=HTMLResponse)
def primeiro_acesso(request: Request, db=Depends(banco)):
    if db.scalar(select(func.count(Usuario.id))):
        return RedirectResponse("/entrar", 303)
    return tela(request, "primeiro_acesso.html")


@app.post("/primeiro-acesso")
async def primeiro_acesso_salvar(request: Request, db=Depends(banco)):
    if db.scalar(select(func.count(Usuario.id))):
        return RedirectResponse("/entrar", 303)
    f = await request.form()
    nome, login, senha = texto(f, "nome"), texto(f, "login").lower(), f.get("senha") or ""
    if not nome or not login or len(senha) < 8:
        avisar(request, "Preencha nome e login, e use uma senha com pelo menos 8 caracteres.", "erro")
        return RedirectResponse("/primeiro-acesso", 303)
    u = Usuario(nome=nome, login=login, senha_hash=util.gerar_hash(senha), perfil="admin")
    db.add(u)
    db.commit()
    request.session["uid"] = u.id
    avisar(request, "Administrador criado. Agora cadastre o primeiro condomínio.")
    return RedirectResponse("/condominios/novo", 303)


@app.get("/entrar", response_class=HTMLResponse)
def entrar(request: Request, db=Depends(banco)):
    if not db.scalar(select(func.count(Usuario.id))):
        return RedirectResponse("/primeiro-acesso", 303)
    return tela(request, "entrar.html")


@app.post("/entrar")
async def entrar_post(request: Request, db=Depends(banco)):
    f = await request.form()
    u = db.scalar(select(Usuario).where(Usuario.login == texto(f, "login").lower()))
    if not u or not u.ativo or not util.conferir_senha(f.get("senha") or "", u.senha_hash):
        avisar(request, "Login ou senha incorretos.", "erro")
        return RedirectResponse("/entrar", 303)
    request.session.clear()
    request.session["uid"] = u.id
    return RedirectResponse("/", 303)


@app.get("/sair")
def sair(request: Request):
    request.session.clear()
    return RedirectResponse("/entrar", 303)


# ------------------------------------------------------------------ usuários
@app.get("/usuarios", response_class=HTMLResponse)
def usuarios(request: Request, u=Depends(usuario_logado), db=Depends(banco)):
    exigir(u, "usuarios")
    lista = db.scalars(select(Usuario).order_by(Usuario.nome)).all()
    return tela(request, "usuarios.html", u, lista=lista, editar=None)


@app.get("/usuarios/{uid}", response_class=HTMLResponse)
def usuario_editar(uid: int, request: Request, u=Depends(usuario_logado), db=Depends(banco)):
    exigir(u, "usuarios")
    lista = db.scalars(select(Usuario).order_by(Usuario.nome)).all()
    return tela(request, "usuarios.html", u, lista=lista, editar=db.get(Usuario, uid))


@app.post("/usuarios/salvar")
async def usuario_salvar(request: Request, u=Depends(usuario_logado), db=Depends(banco)):
    exigir(u, "usuarios")
    f = await request.form()
    uid = f.get("id")
    alvo = db.get(Usuario, int(uid)) if uid else Usuario()
    alvo.nome, alvo.login = texto(f, "nome"), texto(f, "login").lower()
    alvo.perfil = f.get("perfil") if f.get("perfil") in PERFIS else "portaria"
    alvo.ativo = f.get("ativo") == "1" or not uid
    senha = f.get("senha") or ""
    if not alvo.nome or not alvo.login or (not uid and len(senha) < 8) or (senha and len(senha) < 8):
        avisar(request, "Preencha nome e login. A senha precisa ter pelo menos 8 caracteres.", "erro")
        return RedirectResponse(f"/usuarios/{uid}" if uid else "/usuarios", 303)
    if alvo.id == u.id and (alvo.perfil != "admin" or not alvo.ativo):
        avisar(request, "Você não pode tirar o seu próprio acesso de administrador.", "erro")
        return RedirectResponse("/usuarios", 303)
    if senha:
        alvo.senha_hash = util.gerar_hash(senha)
    db.add(alvo)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        avisar(request, "Já existe um usuário com esse login.", "erro")
        return RedirectResponse("/usuarios", 303)
    avisar(request, f"Usuário {alvo.nome} salvo.")
    return RedirectResponse("/usuarios", 303)


# ------------------------------------------------------------------ condomínios
@app.get("/condominios", response_class=HTMLResponse)
def condominios(request: Request, u=Depends(usuario_logado), db=Depends(banco)):
    exigir(u, "editar_condominio")
    lista = db.scalars(select(Condominio).order_by(Condominio.ativo.desc(), Condominio.nome)).all()
    contagem = {
        "unidades": dict(db.execute(select(Unidade.condominio_id, func.count()).group_by(Unidade.condominio_id)).all()),
        "pessoas": dict(db.execute(select(Pessoa.condominio_id, func.count()).where(Pessoa.ativo)
                                   .group_by(Pessoa.condominio_id)).all()),
        "equipamentos": dict(db.execute(select(Equipamento.condominio_id, func.count())
                                        .group_by(Equipamento.condominio_id)).all()),
    }
    return tela(request, "condominios.html", u, lista=lista, contagem=contagem)


@app.get("/condominios/novo", response_class=HTMLResponse)
def condominio_novo(request: Request, u=Depends(usuario_logado)):
    exigir(u, "criar_condominio")
    return tela(request, "condominio_form.html", u, c=None)


@app.get("/condominios/{cid}/editar", response_class=HTMLResponse)
def condominio_editar(cid: int, request: Request, u=Depends(usuario_logado), db=Depends(banco)):
    exigir(u, "editar_condominio")
    return tela(request, "condominio_form.html", u, c=db.get(Condominio, cid))


@app.post("/condominios/salvar")
async def condominio_salvar(request: Request, u=Depends(usuario_logado), db=Depends(banco)):
    f = await request.form()
    cid = f.get("id")
    exigir(u, "editar_condominio" if cid else "criar_condominio")
    c = db.get(Condominio, int(cid)) if cid else Condominio()
    c.nome = texto(f, "nome", 160)
    c.tipo = f.get("tipo") if f.get("tipo") in TIPOS_CONDOMINIO else "residencial"
    c.cnpj = util.so_digitos(f.get("cnpj"))[:14]
    c.endereco, c.cidade = texto(f, "endereco"), texto(f, "cidade", 100)
    c.uf = texto(f, "uf", 2).upper()
    c.telefone, c.observacoes = texto(f, "telefone", 30), texto(f, "observacoes", 2000)
    c.ativo = f.get("ativo", "1") == "1"
    if not c.nome:
        avisar(request, "O nome do condomínio é obrigatório.", "erro")
        return RedirectResponse(f"/condominios/{cid}/editar" if cid else "/condominios/novo", 303)
    db.add(c)
    db.commit()
    request.session["condominio"] = c.id
    avisar(request, f"Condomínio {c.nome} salvo." + ("" if cid else " Agora cadastre as unidades."))
    return RedirectResponse(f"/condominios/{c.id}", 303)


@app.get("/condominios/{cid}", response_class=HTMLResponse)
def condominio_ver(cid: int, request: Request, u=Depends(usuario_logado), db=Depends(banco)):
    exigir(u, "editar_condominio")
    c = db.get(Condominio, cid)
    if not c:
        raise HTTPException(404)
    request.session["condominio"] = c.id
    moradores = dict(db.execute(select(Pessoa.unidade_id, func.count()).where(Pessoa.condominio_id == cid, Pessoa.ativo)
                                .group_by(Pessoa.unidade_id)).all())
    return tela(request, "condominio_ver.html", u, c=c, moradores=moradores)


def _expandir_numeros(texto_numeros: str) -> list[str]:
    """'101-104, 201, 301-302' -> ['101','102','103','104','201','301','302']"""
    saida = []
    for parte in texto_numeros.replace(";", ",").split(","):
        parte = parte.strip()
        if not parte:
            continue
        if "-" in parte:
            a, b = [x.strip() for x in parte.split("-", 1)]
            if a.isdigit() and b.isdigit() and int(a) <= int(b) and int(b) - int(a) < 500:
                saida += [str(n).zfill(len(a)) for n in range(int(a), int(b) + 1)]
                continue
        saida.append(parte[:20])
    return saida


@app.post("/condominios/{cid}/unidades")
async def unidades_adicionar(cid: int, request: Request, u=Depends(usuario_logado), db=Depends(banco)):
    exigir(u, "editar_condominio")
    c = db.get(Condominio, cid)
    f = await request.form()
    bloco = texto(f, "bloco", 40)
    tipo = f.get("tipo") if f.get("tipo") in TIPOS_UNIDADE else "apartamento"
    vagas = int(f.get("vagas")) if (f.get("vagas") or "").isdigit() else 0
    existentes = {(x.bloco, x.numero) for x in c.unidades}
    novos = [n for n in _expandir_numeros(f.get("numeros") or "") if (bloco, n) not in existentes]
    for n in novos:
        db.add(Unidade(condominio_id=cid, bloco=bloco, numero=n, tipo=tipo, vagas=vagas, empresa=texto(f, "empresa", 160)))
    db.commit()
    avisar(request, f"{len(novos)} unidade(s) adicionada(s)." if novos else "Nenhuma unidade nova (já existiam ou faltou o número).",
           "ok" if novos else "erro")
    return RedirectResponse(f"/condominios/{cid}#unidades", 303)


@app.post("/unidades/{uid}/salvar")
async def unidade_salvar(uid: int, request: Request, u=Depends(usuario_logado), db=Depends(banco)):
    exigir(u, "editar_condominio")
    un = db.get(Unidade, uid)
    f = await request.form()
    un.empresa = texto(f, "empresa", 160)
    un.vagas = int(f.get("vagas")) if (f.get("vagas") or "").isdigit() else un.vagas
    db.commit()
    avisar(request, f"Unidade {un.rotulo} salva.")
    return RedirectResponse(f"/condominios/{un.condominio_id}#unidades", 303)


@app.post("/unidades/{uid}/excluir")
def unidade_excluir(uid: int, request: Request, u=Depends(usuario_logado), db=Depends(banco)):
    exigir(u, "editar_condominio")
    un = db.get(Unidade, uid)
    cid = un.condominio_id
    if db.scalar(select(func.count(Pessoa.id)).where(Pessoa.unidade_id == uid)):
        avisar(request, f"A unidade {un.rotulo} tem pessoas cadastradas e não pode ser excluída.", "erro")
    else:
        db.delete(un)
        db.commit()
        avisar(request, "Unidade excluída.")
    return RedirectResponse(f"/condominios/{cid}#unidades", 303)


# ------------------------------------------------------------------ pessoas
@app.get("/pessoas", response_class=HTMLResponse)
def pessoas(request: Request, u=Depends(usuario_logado), db=Depends(banco)):
    exigir(u, "pessoas")
    c = condominio_escolhido(request, db)
    if not c:
        avisar(request, "Cadastre um condomínio primeiro.", "erro")
        return RedirectResponse("/condominios", 303)
    q = (request.query_params.get("q") or "").strip()
    tipo = request.query_params.get("tipo") or ""
    inativos = request.query_params.get("inativos") == "1"
    consulta = select(Pessoa).where(Pessoa.condominio_id == c.id)
    if not inativos:
        consulta = consulta.where(Pessoa.ativo)
    if tipo in TIPOS_PESSOA:
        consulta = consulta.where(Pessoa.tipo == tipo)
    if q:
        dig = util.so_digitos(q)
        cond = [Pessoa.nome.ilike(f"%{q}%")]
        if dig:
            cond.append(Pessoa.cpf.contains(dig))
        placa = util.normalizar_placa(q)
        if len(placa) >= 3:
            cond.append(Pessoa.id.in_(select(Veiculo.pessoa_id).where(Veiculo.placa.contains(placa))))
        consulta = consulta.where(or_(*cond))
    lista = db.scalars(consulta.order_by(Pessoa.nome).limit(500)).all()
    return tela(request, "pessoas.html", u, c=c, lista=lista, q=q, tipo=tipo, inativos=inativos,
                condominios=condominios_do_menu(db))


@app.get("/pessoas/nova", response_class=HTMLResponse)
def pessoa_nova(request: Request, u=Depends(usuario_logado), db=Depends(banco)):
    exigir(u, "pessoas")
    c = condominio_escolhido(request, db)
    if not c:
        return RedirectResponse("/condominios", 303)
    return tela(request, "pessoa_form.html", u, c=c, p=None, tipo=request.query_params.get("tipo", ""),
                r=request.session.pop("rascunho", {}))


@app.get("/pessoas/{pid}", response_class=HTMLResponse)
def pessoa_editar(pid: int, request: Request, u=Depends(usuario_logado), db=Depends(banco)):
    exigir(u, "pessoas")
    p = db.get(Pessoa, pid)
    if not p:
        raise HTTPException(404)
    request.session["condominio"] = p.condominio_id
    return tela(request, "pessoa_form.html", u, c=p.condominio, p=p, tipo=p.tipo,
                r=request.session.pop("rascunho", {}))


@app.post("/pessoas/salvar")
async def pessoa_salvar(request: Request, u=Depends(usuario_logado), db=Depends(banco)):
    exigir(u, "pessoas")
    f = await request.form()
    pid = f.get("id")
    p = db.get(Pessoa, int(pid)) if pid else Pessoa(condominio_id=int(f.get("condominio_id")))
    volta = f"/pessoas/{pid}" if pid else f"/pessoas/nova?condominio={p.condominio_id}"
    erros = []

    cpf = util.so_digitos(f.get("cpf"))
    if not util.cpf_valido(cpf):
        erros.append("CPF inválido. Confira os números.")
    tipo = f.get("tipo")
    if tipo not in TIPOS_PESSOA:
        erros.append("Escolha o tipo de pessoa.")
    nome = texto(f, "nome", 160)
    if len(nome.split()) < 2:
        erros.append("Digite o nome completo.")
    unidade_id = int(f.get("unidade_id")) if (f.get("unidade_id") or "").isdigit() else None
    if unidade_id:
        un = db.get(Unidade, unidade_id)
        if not un or un.condominio_id != p.condominio_id:
            unidade_id = None
    if tipo in PRECISA_UNIDADE and not unidade_id:
        erros.append("Escolha a unidade.")
    valido_ate = util.ler_data(f.get("valido_ate"))
    if tipo == "visitante" and not valido_ate:
        erros.append("Para visitante, informe até quando o acesso vale.")
    if not pid and f.get("consentimento") != "1":
        erros.append("É preciso registrar o consentimento da pessoa para uso da foto e dos dados.")

    try:
        nova_rosto = await foto_do_form(f, "foto_rosto")
        nova_cracha = await foto_do_form(f, "foto_cracha")
    except ValueError as e:
        erros.append(str(e))
        nova_rosto = nova_cracha = None
    if not (nova_rosto or p.foto_rosto):
        erros.append("A foto do rosto é obrigatória.")
    if tipo in PRECISA_CRACHA and not (nova_cracha or p.foto_cracha):
        erros.append("Para funcionário e prestador, a foto do crachá é obrigatória.")

    if erros:
        for x in (nova_rosto, nova_cracha):
            util.apagar_foto(x)
        for e in erros:
            avisar(request, e, "erro")
        request.session["rascunho"] = {k: v[:300] for k, v in f.items() if isinstance(v, str)}
        return RedirectResponse(volta, 303)

    p.cpf, p.tipo, p.nome, p.unidade_id = cpf, tipo, nome, unidade_id
    p.nascimento = util.ler_data(f.get("nascimento"))
    p.telefone, p.email = texto(f, "telefone", 30), texto(f, "email", 160)
    p.empresa, p.funcao = texto(f, "empresa", 160), texto(f, "funcao", 100)
    p.valido_de, p.valido_ate = util.ler_data(f.get("valido_de")), valido_ate
    p.observacoes = texto(f, "observacoes", 2000)
    p.ativo = f.get("ativo", "1") == "1"
    if not pid:
        p.consentimento_em = datetime.now()
    if nova_rosto:
        util.apagar_foto(p.foto_rosto)
        p.foto_rosto = nova_rosto
    if nova_cracha:
        util.apagar_foto(p.foto_cracha)
        p.foto_cracha = nova_cracha
    db.add(p)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        util.apagar_foto(nova_rosto)
        util.apagar_foto(nova_cracha)
        avisar(request, "Esse CPF já está cadastrado neste condomínio.", "erro")
        return RedirectResponse(volta, 303)
    request.session.pop("rascunho", None)
    avisar(request, f"{p.nome} salvo(a).")
    return RedirectResponse(f"/pessoas/{p.id}", 303)


@app.post("/pessoas/{pid}/veiculos")
async def veiculo_adicionar(pid: int, request: Request, u=Depends(usuario_logado), db=Depends(banco)):
    exigir(u, "pessoas")
    p = db.get(Pessoa, pid)
    f = await request.form()
    placa = util.normalizar_placa(f.get("placa"))
    if not util.placa_valida(placa):
        avisar(request, "Placa inválida. Use o formato ABC1234 ou ABC1D23.", "erro")
        return RedirectResponse(f"/pessoas/{pid}#veiculos", 303)
    db.add(Veiculo(condominio_id=p.condominio_id, pessoa_id=p.id, unidade_id=p.unidade_id, placa=placa,
                   marca=texto(f, "marca", 60), modelo=texto(f, "modelo", 80), cor=texto(f, "cor", 40),
                   ano=texto(f, "ano", 9), tag=texto(f, "tag", 40)))
    try:
        db.commit()
        avisar(request, f"Veículo {placa} adicionado.")
    except IntegrityError:
        db.rollback()
        avisar(request, f"A placa {placa} já está cadastrada neste condomínio.", "erro")
    return RedirectResponse(f"/pessoas/{pid}#veiculos", 303)


@app.post("/veiculos/{vid}/excluir")
def veiculo_excluir(vid: int, request: Request, u=Depends(usuario_logado), db=Depends(banco)):
    exigir(u, "pessoas")
    v = db.get(Veiculo, vid)
    pid = v.pessoa_id
    db.delete(v)
    db.commit()
    avisar(request, f"Veículo {v.placa} removido.")
    return RedirectResponse(f"/pessoas/{pid}#veiculos", 303)


@app.get("/api/cpf/{cpf}")
def api_cpf(cpf: str, condominio: int, u=Depends(usuario_logado), db=Depends(banco)):
    """Valida o CPF e procura na NOSSA base: se a pessoa já foi cadastrada em outro condomínio, reaproveita os dados."""
    exigir(u, "pessoas")
    c = util.so_digitos(cpf)
    if not util.cpf_valido(c):
        return JSONResponse({"valido": False})
    aqui = db.scalar(select(Pessoa).where(Pessoa.condominio_id == condominio, Pessoa.cpf == c))
    if aqui:
        return {"valido": True, "ja_cadastrado": {"id": aqui.id, "nome": aqui.nome}}
    outro = db.scalar(select(Pessoa).where(Pessoa.cpf == c).order_by(Pessoa.criado_em.desc()))
    if outro:
        return {"valido": True, "encontrado": {"nome": outro.nome, "telefone": outro.telefone, "email": outro.email,
                                               "nascimento": outro.nascimento.isoformat() if outro.nascimento else ""}}
    return {"valido": True}


@app.get("/fotos/{nome}")
def foto(nome: str, u=Depends(usuario_logado)):
    arq = PASTA_FOTOS / nome
    if not util.re.fullmatch(r"[0-9a-f]{32}\.jpg", nome) or not arq.exists():
        raise HTTPException(404)
    return FileResponse(arq, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=3600"})


# ------------------------------------------------------------------ equipamentos
@app.get("/equipamentos", response_class=HTMLResponse)
def equipamentos(request: Request, u=Depends(usuario_logado), db=Depends(banco)):
    exigir(u, "ver_equipamentos")
    c = condominio_escolhido(request, db)
    if not c:
        avisar(request, "Cadastre um condomínio primeiro.", "erro")
        return RedirectResponse("/condominios", 303)
    lista = db.scalars(select(Equipamento).where(Equipamento.condominio_id == c.id)
                       .order_by(Equipamento.tipo, Equipamento.nome)).all()
    return tela(request, "equipamentos.html", u, c=c, lista=lista, condominios=condominios_do_menu(db))


@app.get("/equipamentos/novo", response_class=HTMLResponse)
def equipamento_novo(request: Request, u=Depends(usuario_logado), db=Depends(banco)):
    exigir(u, "editar_equipamentos")
    return tela(request, "equipamento_form.html", u, c=condominio_escolhido(request, db), e=None,
                PORTA_PADRAO=PORTA_PADRAO)


@app.get("/equipamentos/{eid}", response_class=HTMLResponse)
def equipamento_editar(eid: int, request: Request, u=Depends(usuario_logado), db=Depends(banco)):
    exigir(u, "ver_equipamentos")
    e = db.get(Equipamento, eid)
    if not e:
        raise HTTPException(404)
    return tela(request, "equipamento_form.html", u, c=e.condominio, e=e, PORTA_PADRAO=PORTA_PADRAO)


@app.post("/equipamentos/salvar")
async def equipamento_salvar(request: Request, u=Depends(usuario_logado), db=Depends(banco)):
    exigir(u, "editar_equipamentos")
    f = await request.form()
    eid = f.get("id")
    e = db.get(Equipamento, int(eid)) if eid else Equipamento(condominio_id=int(f.get("condominio_id")))
    e.nome = texto(f, "nome", 120)
    e.tipo = f.get("tipo") if f.get("tipo") in TIPOS_EQUIPAMENTO else "facial"
    e.fabricante, e.modelo = texto(f, "fabricante", 60), texto(f, "modelo", 80)
    e.numero_serie, e.ip = texto(f, "numero_serie", 80), texto(f, "ip", 100)
    e.porta = int(f.get("porta")) if (f.get("porta") or "").isdigit() and 0 < int(f.get("porta")) < 65536 else None
    e.usuario = texto(f, "usuario", 80)
    if f.get("senha"):  # senha em branco = mantém a atual
        e.senha = (f.get("senha") or "")[:200]
    e.sentido = f.get("sentido") if f.get("sentido") in SENTIDOS else "entrada"
    e.local, e.observacoes = texto(f, "local", 120), texto(f, "observacoes", 2000)
    e.ativo = f.get("ativo", "1") == "1"
    if not e.nome:
        avisar(request, "Dê um nome ao equipamento (ex.: Facial portão social).", "erro")
        return RedirectResponse(f"/equipamentos/{eid}" if eid else "/equipamentos/novo", 303)
    db.add(e)
    db.commit()
    avisar(request, f"Equipamento {e.nome} salvo.")
    return RedirectResponse("/equipamentos", 303)


@app.post("/equipamentos/{eid}/testar")
def equipamento_testar(eid: int, request: Request, u=Depends(usuario_logado), db=Depends(banco)):
    """Testa se o endereço e a porta do equipamento respondem na rede."""
    exigir(u, "ver_equipamentos")
    e = db.get(Equipamento, eid)
    ok = False
    if e.ip and e.porta:
        try:
            with socket.create_connection((e.ip, e.porta), timeout=3):
                ok = True
        except OSError:
            ok = False
    e.ultimo_teste_em, e.ultimo_teste_ok = datetime.now(), ok
    db.commit()
    if ok:
        avisar(request, f"{e.nome} respondeu em {e.ip}:{e.porta}.")
    else:
        avisar(request, f"{e.nome} não respondeu em {e.ip or '(sem IP)'}:{e.porta or '(sem porta)'}. "
                        "Confira o IP, a porta e se este computador está na mesma rede.", "erro")
    return RedirectResponse("/equipamentos", 303)


@app.post("/equipamentos/{eid}/excluir")
def equipamento_excluir(eid: int, request: Request, u=Depends(usuario_logado), db=Depends(banco)):
    exigir(u, "editar_equipamentos")
    e = db.get(Equipamento, eid)
    db.delete(e)
    db.commit()
    avisar(request, f"Equipamento {e.nome} excluído.")
    return RedirectResponse("/equipamentos", 303)


@app.exception_handler(HTTPException)
async def _erro_http(request: Request, exc: HTTPException):
    if request.url.path.startswith("/api/"):
        return JSONResponse({"erro": exc.detail}, status_code=exc.status_code)
    msg = exc.detail if exc.status_code == 403 else "Página não encontrada."
    return HTMLResponse(f"<!doctype html><meta charset=utf-8><link rel=stylesheet href=/static/estilo.css>"
                        f"<main class=centro><h1>{exc.status_code}</h1><p>{msg}</p><p><a href=/>Voltar ao início</a></p></main>",
                        status_code=exc.status_code)

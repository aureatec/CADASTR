"""Funções de apoio: senhas, CPF, placa, fotos."""
import hashlib
import hmac
import io
import os
import re
import uuid
from datetime import date

from .db import PASTA_FOTOS

# ------------------------------------------------------------------ senhas
def gerar_hash(senha: str) -> str:
    sal = os.urandom(16)
    h = hashlib.pbkdf2_hmac("sha256", senha.encode(), sal, 240_000)
    return f"pbkdf2${sal.hex()}${h.hex()}"


def conferir_senha(senha: str, guardado: str) -> bool:
    try:
        _, sal, h = guardado.split("$")
    except ValueError:
        return False
    novo = hashlib.pbkdf2_hmac("sha256", senha.encode(), bytes.fromhex(sal), 240_000)
    return hmac.compare_digest(novo.hex(), h)


# ------------------------------------------------------------------ CPF
def so_digitos(texto: str) -> str:
    return re.sub(r"\D", "", texto or "")


def cpf_valido(cpf: str) -> bool:
    """Confere os dígitos verificadores (sem consulta externa, sem custo)."""
    c = so_digitos(cpf)
    if len(c) != 11 or c == c[0] * 11:
        return False
    for n in (9, 10):
        soma = sum(int(c[i]) * (n + 1 - i) for i in range(n))
        dv = (soma * 10) % 11 % 10
        if dv != int(c[n]):
            return False
    return True


def formatar_cpf(cpf: str) -> str:
    c = so_digitos(cpf)
    return f"{c[:3]}.{c[3:6]}.{c[6:9]}-{c[9:]}" if len(c) == 11 else cpf


def cpf_mascarado(cpf: str) -> str:
    """Mostra só parte do CPF nas listas (LGPD)."""
    c = so_digitos(cpf)
    return f"***.{c[3:6]}.{c[6:9]}-**" if len(c) == 11 else cpf


# ------------------------------------------------------------------ placa
def normalizar_placa(placa: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", (placa or "").upper())


def placa_valida(placa: str) -> bool:
    """ABC1234 (antiga) ou ABC1D23 (Mercosul)."""
    return bool(re.fullmatch(r"[A-Z]{3}[0-9][A-Z0-9][0-9]{2}", normalizar_placa(placa)))


# ------------------------------------------------------------------ fotos
TAMANHO_MAXIMO = 8 * 1024 * 1024


def salvar_foto(conteudo: bytes) -> str:
    """Guarda a foto como JPEG de até 800 px (tamanho que os leitores faciais aceitam). Devolve o nome do arquivo."""
    from PIL import Image, ImageOps

    if len(conteudo) > TAMANHO_MAXIMO:
        raise ValueError("A foto passa de 8 MB.")
    try:
        img = Image.open(io.BytesIO(conteudo))
        img = ImageOps.exif_transpose(img).convert("RGB")
    except Exception:
        raise ValueError("O arquivo enviado não é uma imagem.")
    img.thumbnail((800, 800))
    nome = f"{uuid.uuid4().hex}.jpg"
    img.save(PASTA_FOTOS / nome, "JPEG", quality=85)
    return nome


def apagar_foto(nome: str):
    if nome and re.fullmatch(r"[0-9a-f]{32}\.jpg", nome):
        try:
            (PASTA_FOTOS / nome).unlink()
        except FileNotFoundError:
            pass


# ------------------------------------------------------------------ datas
def ler_data(texto: str) -> date | None:
    try:
        return date.fromisoformat(texto) if texto else None
    except ValueError:
        return None

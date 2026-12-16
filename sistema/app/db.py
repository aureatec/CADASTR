"""Banco de dados: tabelas do sistema (SQLite por padrão, PostgreSQL na nuvem pela variável DATABASE_URL)."""
import os
from datetime import date, datetime
from pathlib import Path

from sqlalchemy import (Boolean, Date, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint,
                        create_engine)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, sessionmaker

PASTA_DADOS = Path(os.environ.get("PASTA_DADOS", Path(__file__).resolve().parent.parent / "dados"))
PASTA_FOTOS = PASTA_DADOS / "fotos"
PASTA_FOTOS.mkdir(parents=True, exist_ok=True)

URL = os.environ.get("DATABASE_URL", f"sqlite:///{PASTA_DADOS / 'sistema.db'}")
engine = create_engine(URL, connect_args={"check_same_thread": False} if URL.startswith("sqlite") else {})
Sessao = sessionmaker(bind=engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


class Usuario(Base):
    """Quem entra no painel: administrador, gerente ou portaria."""
    __tablename__ = "usuarios"
    id: Mapped[int] = mapped_column(primary_key=True)
    nome: Mapped[str] = mapped_column(String(120))
    login: Mapped[str] = mapped_column(String(120), unique=True)
    senha_hash: Mapped[str] = mapped_column(String(200))
    perfil: Mapped[str] = mapped_column(String(20))  # admin | gerente | portaria
    ativo: Mapped[bool] = mapped_column(Boolean, default=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)


class Condominio(Base):
    __tablename__ = "condominios"
    id: Mapped[int] = mapped_column(primary_key=True)
    nome: Mapped[str] = mapped_column(String(160))
    tipo: Mapped[str] = mapped_column(String(20))  # residencial | comercial
    cnpj: Mapped[str] = mapped_column(String(20), default="")
    endereco: Mapped[str] = mapped_column(String(250), default="")
    cidade: Mapped[str] = mapped_column(String(100), default="")
    uf: Mapped[str] = mapped_column(String(2), default="")
    telefone: Mapped[str] = mapped_column(String(30), default="")
    observacoes: Mapped[str] = mapped_column(Text, default="")
    ativo: Mapped[bool] = mapped_column(Boolean, default=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)

    unidades: Mapped[list["Unidade"]] = relationship(back_populates="condominio", order_by="Unidade.bloco, Unidade.numero")


class Unidade(Base):
    """Apartamento, casa, sala ou loja."""
    __tablename__ = "unidades"
    __table_args__ = (UniqueConstraint("condominio_id", "bloco", "numero"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    condominio_id: Mapped[int] = mapped_column(ForeignKey("condominios.id"))
    bloco: Mapped[str] = mapped_column(String(40), default="")
    numero: Mapped[str] = mapped_column(String(20))
    tipo: Mapped[str] = mapped_column(String(20), default="apartamento")  # apartamento | casa | sala | loja
    empresa: Mapped[str] = mapped_column(String(160), default="")  # comercial: empresa que ocupa a sala
    vagas: Mapped[int] = mapped_column(Integer, default=0)
    observacoes: Mapped[str] = mapped_column(Text, default="")

    condominio: Mapped[Condominio] = relationship(back_populates="unidades")

    @property
    def rotulo(self):
        return f"{self.bloco} - {self.numero}" if self.bloco else self.numero


class Pessoa(Base):
    __tablename__ = "pessoas"
    __table_args__ = (UniqueConstraint("condominio_id", "cpf"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    condominio_id: Mapped[int] = mapped_column(ForeignKey("condominios.id"))
    unidade_id: Mapped[int | None] = mapped_column(ForeignKey("unidades.id"), nullable=True)
    tipo: Mapped[str] = mapped_column(String(20))
    cpf: Mapped[str] = mapped_column(String(11))
    nome: Mapped[str] = mapped_column(String(160))
    nascimento: Mapped[date | None] = mapped_column(Date, nullable=True)
    telefone: Mapped[str] = mapped_column(String(30), default="")
    email: Mapped[str] = mapped_column(String(160), default="")
    empresa: Mapped[str] = mapped_column(String(160), default="")  # prestador / funcionário terceirizado
    funcao: Mapped[str] = mapped_column(String(100), default="")
    foto_rosto: Mapped[str] = mapped_column(String(80), default="")
    foto_cracha: Mapped[str] = mapped_column(String(80), default="")
    valido_de: Mapped[date | None] = mapped_column(Date, nullable=True)
    valido_ate: Mapped[date | None] = mapped_column(Date, nullable=True)
    consentimento_em: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    ativo: Mapped[bool] = mapped_column(Boolean, default=True)
    observacoes: Mapped[str] = mapped_column(Text, default="")
    criado_em: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)

    condominio: Mapped[Condominio] = relationship()
    unidade: Mapped[Unidade | None] = relationship()
    veiculos: Mapped[list["Veiculo"]] = relationship(back_populates="pessoa")


class Veiculo(Base):
    __tablename__ = "veiculos"
    __table_args__ = (UniqueConstraint("condominio_id", "placa"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    condominio_id: Mapped[int] = mapped_column(ForeignKey("condominios.id"))
    pessoa_id: Mapped[int | None] = mapped_column(ForeignKey("pessoas.id"), nullable=True)
    unidade_id: Mapped[int | None] = mapped_column(ForeignKey("unidades.id"), nullable=True)
    placa: Mapped[str] = mapped_column(String(7))
    marca: Mapped[str] = mapped_column(String(60), default="")
    modelo: Mapped[str] = mapped_column(String(80), default="")
    cor: Mapped[str] = mapped_column(String(40), default="")
    ano: Mapped[str] = mapped_column(String(9), default="")
    tag: Mapped[str] = mapped_column(String(40), default="")  # número da tag veicular (Control iD)

    pessoa: Mapped[Pessoa | None] = relationship(back_populates="veiculos")
    unidade: Mapped[Unidade | None] = relationship()


class Equipamento(Base):
    __tablename__ = "equipamentos"
    id: Mapped[int] = mapped_column(primary_key=True)
    condominio_id: Mapped[int] = mapped_column(ForeignKey("condominios.id"))
    nome: Mapped[str] = mapped_column(String(120))
    tipo: Mapped[str] = mapped_column(String(20))  # facial | lpr | tag | gravador | camera | controladora
    fabricante: Mapped[str] = mapped_column(String(60), default="")
    modelo: Mapped[str] = mapped_column(String(80), default="")
    numero_serie: Mapped[str] = mapped_column(String(80), default="")
    ip: Mapped[str] = mapped_column(String(100), default="")
    porta: Mapped[int | None] = mapped_column(Integer, nullable=True)
    usuario: Mapped[str] = mapped_column(String(80), default="")
    senha: Mapped[str] = mapped_column(String(200), default="")
    sentido: Mapped[str] = mapped_column(String(10), default="entrada")  # entrada | saida | ambos
    local: Mapped[str] = mapped_column(String(120), default="")
    ativo: Mapped[bool] = mapped_column(Boolean, default=True)
    observacoes: Mapped[str] = mapped_column(Text, default="")
    ultimo_teste_em: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    ultimo_teste_ok: Mapped[bool | None] = mapped_column(Boolean, nullable=True)

    condominio: Mapped[Condominio] = relationship()


def criar_tabelas():
    Base.metadata.create_all(engine)

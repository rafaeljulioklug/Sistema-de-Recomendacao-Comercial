from sqlalchemy import Column, Index, Integer, String
from sqlalchemy.orm import relationship

from src.backend.app.core.database import Base
from src.backend.app.core.types import TextoCriptografado


class Cliente(Base):
    __tablename__ = "clientes"

    id = Column(Integer, primary_key=True, autoincrement=True)

    razao_social = Column(TextoCriptografado(512), nullable=False)
    nome_fantasia = Column(TextoCriptografado(512), nullable=True)

    cnpj_cpf = Column(TextoCriptografado(512), nullable=True)

    cnpj_hash = Column(String(64), unique=True, index=True, nullable=True)

    cep = Column(String(10), nullable=True)
    grupo_economico = Column(String(100), index=True, nullable=True)
    micro_regiao = Column(String(50), index=True, nullable=True)
    cidade = Column(String(100), nullable=True)
    estado = Column(String(2), nullable=True)

    vendas = relationship(
        "Venda",
        back_populates="cliente",
        cascade="all, delete-orphan",
        lazy="select",
    )

    def __repr__(self) -> str:
        return f"<Cliente id={self.id} grupo_economico='{self.grupo_economico}'>"

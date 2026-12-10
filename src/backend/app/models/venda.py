from sqlalchemy import (
    Column,
    Integer,
    Float,
    ForeignKey,
    Date,
    String,
    UniqueConstraint,
    Boolean,
    true,
)
from sqlalchemy.orm import relationship
from src.backend.app.core.database import Base


class Venda(Base):
    __tablename__ = "vendas"
    __table_args__ = (
        UniqueConstraint("fabrica_id", "numero_pedido", name="uq_venda_fabrica_pedido"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    numero_pedido = Column(String(50), index=True)
    cliente_id = Column(
        Integer,
        ForeignKey("clientes.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    vendedor_id = Column(
        Integer, ForeignKey("vendedores.id"), nullable=True, index=True
    )
    fabrica_id = Column(Integer, ForeignKey("fabricas.id"), nullable=False, index=True)
    data_venda = Column(Date, nullable=False, index=True)
    valor_total = Column(Float, default=0.0, nullable=False)
    classificacao = Column(
        String(30),
        default="NAO_REVISADO",
        server_default="NAO_REVISADO",
        nullable=False,
    )
    considerar_analises = Column(
        Boolean, default=True, server_default=true(), nullable=False
    )
    nova_compra = Column(Boolean, default=True, server_default=true(), nullable=False)

    cliente = relationship("Cliente", back_populates="vendas")
    fabrica = relationship("Fabrica", back_populates="vendas")
    itens = relationship(
        "ItemVenda", back_populates="venda", cascade="all, delete-orphan"
    )

    def __repr__(self):
        return f"<Venda id={self.id} pedido='{self.numero_pedido}' total={self.valor_total}>"

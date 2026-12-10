from src.backend.app.core.database import Base
from .cliente import Cliente
from .vendedor import Vendedor
from .fabrica import Fabrica
from .produto import Produto
from .venda import Venda
from .item_venda import ItemVenda
from .usuario import Usuario
from .cliente_analises import (
    AlertaComercial,
    IndicadoresCliente,
    IndicadoresFabrica,
    ResumoVendasGeral,
)
from .importacao import Importacao

from .regra_negocio import RegraNegocio
from .acao_alerta import AcaoAlerta
from .revisao_pedido import RevisaoPedido

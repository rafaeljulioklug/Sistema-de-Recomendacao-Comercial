from collections import defaultdict
from typing import Any, Dict, List, Set
from sqlalchemy.orm import Session

from src.backend.app.models.fabrica import Fabrica
from src.backend.app.models.item_venda import ItemVenda
from src.backend.app.models.produto import Produto
from src.backend.app.models.venda import Venda
from src.backend.app.services.regras_service import MotorRegras
from src.backend.app.services.datas import hoje_comercial

MAXIMO_PRODUTOS_SELECIONADOS = 20
MINIMO_PEDIDOS_ANALISADOS = 5
CONFIANCA_MINIMA = 0.20
SUGESTOES_PADRAO = 4


class SelecaoInvalida(ValueError):
    pass


class ServicoAssociacaoProdutos:

    def __init__(self, db_session: Session):
        self.db = db_session

    def _carregar_cestas_pedidos(self, fabrica_id: int | None = None) -> List[Set[int]]:
        """Considera os pedidos elegíveis da fábrica com itens conhecidos."""
        consulta = (
            self.db.query(Venda.id, ItemVenda.produto_id)
            .join(ItemVenda, ItemVenda.venda_id == Venda.id)
            .filter(Venda.data_venda <= hoje_comercial())
        )
        if fabrica_id is not None:
            consulta = consulta.filter(Venda.fabrica_id == fabrica_id)

        produtos_por_pedido: Dict[int, Set[int]] = defaultdict(set)
        for venda_id, produto_id in consulta.all():
            produtos_por_pedido[venda_id].add(produto_id)

        return list(produtos_por_pedido.values())

    def _fabrica_da_selecao(self, produto_ids: List[int], motor: MotorRegras) -> int:
        if len(set(produto_ids)) > MAXIMO_PRODUTOS_SELECIONADOS:
            raise SelecaoInvalida(
                f"Selecione até {MAXIMO_PRODUTOS_SELECIONADOS} produtos."
            )
        desconhecidos = [pid for pid in produto_ids if pid not in motor.produtos]
        if desconhecidos:
            raise SelecaoInvalida("Produto não encontrado na base.")
        fabricas = {motor.produtos[pid].fabrica_id for pid in produto_ids}
        if len(fabricas) > 1:
            raise SelecaoInvalida("Selecione produtos de uma única fábrica.")
        return fabricas.pop()

    def recomendar_compras_conjuntas(
        self,
        produto_ids: List[int],
        limite_sugestoes: int = SUGESTOES_PADRAO,
        confianca_minima: float = CONFIANCA_MINIMA,
        cliente_id: int | None = None,
    ) -> List[Dict[str, Any]]:
        """O antecedente é atendido por pelo menos um dos códigos selecionados. As medidas usam contagens de pedidos da fábrica."""
        if not produto_ids:
            return []

        motor = MotorRegras(self.db)
        fabrica_id = self._fabrica_da_selecao(produto_ids, motor)
        if cliente_id is not None and motor.bloqueada(cliente_id, fabrica_id):
            return []

        cestas = [
            {motor.produto(pid, cliente_id) for pid in cesta}
            for cesta in self._carregar_cestas_pedidos(fabrica_id)
        ]
        total_pedidos = len(cestas)
        if total_pedidos < MINIMO_PEDIDOS_ANALISADOS:
            return []

        produtos_selecionados = {motor.produto(pid, cliente_id) for pid in produto_ids}
        pedidos_com_antecedente = 0
        frequencia_individual: Dict[int, int] = defaultdict(int)
        coocorrencias: Dict[int, int] = defaultdict(int)

        for cesta in cestas:
            for item in cesta:
                frequencia_individual[item] += 1

            if produtos_selecionados & cesta:
                pedidos_com_antecedente += 1
                for item in cesta:
                    if item not in produtos_selecionados:
                        coocorrencias[item] += 1

        if pedidos_com_antecedente == 0 or not coocorrencias:
            return []

        regras = []
        for prod_id, contagem_conjunta in coocorrencias.items():
            confianca = contagem_conjunta / pedidos_com_antecedente
            if confianca < confianca_minima:
                continue

            suporte_consequente = frequencia_individual[prod_id] / total_pedidos
            lift = (confianca / suporte_consequente) if suporte_consequente > 0 else 0.0

            if lift > 1.0:
                regras.append(
                    {
                        "produto_id": prod_id,
                        "suporte_pct": round(
                            contagem_conjunta / total_pedidos * 100, 1
                        ),
                        "confianca_pct": round(confianca * 100, 1),
                        "lift": round(lift, 2),
                        "ocorrencias_conjuntas": contagem_conjunta,
                    }
                )

        regras.sort(key=lambda x: (x["lift"], x["confianca_pct"]), reverse=True)
        melhores_associacoes = regras[:limite_sugestoes]

        if not melhores_associacoes:
            return []

        ids_sugeridos = [r["produto_id"] for r in melhores_associacoes]
        produtos_db = {
            p.id: p
            for p in self.db.query(
                Produto.id,
                Produto.sku,
                Produto.nome,
                Produto.fabrica_id,
                Fabrica.nome_fantasia,
            )
            .join(Fabrica, Fabrica.id == Produto.fabrica_id)
            .filter(Produto.id.in_(ids_sugeridos))
            .all()
        }

        resultado = []
        for r in melhores_associacoes:
            prod = produtos_db.get(r["produto_id"])
            if not prod:
                continue

            resultado.append(
                {
                    "produto_id": prod.id,
                    "sku": prod.sku,
                    "nome": prod.nome,
                    "fabrica_id": prod.fabrica_id,
                    "fabrica": prod.nome_fantasia,
                    "suporte_pct": r["suporte_pct"],
                    "confianca_pct": r["confianca_pct"],
                    "lift": r["lift"],
                    "pedidos_analisados": total_pedidos,
                    "pedidos_com_antecedente": pedidos_com_antecedente,
                    "ocorrencias_conjuntas": r["ocorrencias_conjuntas"],
                    "motivo": (
                        f"Comprado junto em {r['ocorrencias_conjuntas']} de {pedidos_com_antecedente} pedidos "
                        f"com os produtos selecionados ({r['confianca_pct']}%; lift {r['lift']})."
                    ),
                }
            )

        return resultado

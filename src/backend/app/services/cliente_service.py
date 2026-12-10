from src.backend.app.services.datas import hoje_comercial
from collections import defaultdict
from datetime import date
import re
from typing import Any, Dict, List, Optional
from dateutil.relativedelta import relativedelta
from sqlalchemy import or_
from sqlalchemy.orm import Session

from src.backend.app.core.security import gerar_indice_documento
from src.backend.app.services.identidade_cliente import IdentidadeCliente
from src.backend.app.services.regras_service import MotorRegras
from src.backend.app.services.ritmo_compras import calcular_ritmo, comparar_produtos
from src.backend.app.models.cliente import Cliente
from src.backend.app.models.fabrica import Fabrica
from src.backend.app.models.item_venda import ItemVenda
from src.backend.app.models.produto import Produto
from src.backend.app.models.venda import Venda
from src.backend.app.services.colaborativo_service import (
    ServicoRecomendacaoColaborativa,
)
from src.backend.app.services.evidencia_produtos import (
    ultimos_pedidos_sem_itens,
    recompra_nao_confirmada,
    origem_pedido,
    origens_produtos,
)


class ClienteService:

    def __init__(self, db_session: Session):
        self.db = db_session
        self.colaborativo = ServicoRecomendacaoColaborativa(db_session=db_session)

    def buscar_por_termo(
        self, termo: str, limite: Optional[int] = 15, fabrica_id: Optional[int] = None
    ) -> List[Dict[str, Any]]:

        import unicodedata

        def normalizar(s):
            return "".join(
                c
                for c in unicodedata.normalize("NFKD", s or "")
                if not unicodedata.combining(c)
            ).casefold()

        alvo = normalizar(termo.strip())
        if not alvo:
            return []
        digitos = re.sub(r"\D", "", termo)
        hash_alvo = (
            gerar_indice_documento(digitos) if len(digitos) in (11, 14) else None
        )
        resultados = []
        consulta = self.db.query(Cliente).order_by(Cliente.id)
        if hash_alvo:
            consulta = consulta.filter(Cliente.cnpj_hash == hash_alvo)
        if fabrica_id is not None:
            consulta = consulta.filter(
                self.db.query(Venda.id)
                .filter(Venda.cliente_id == Cliente.id, Venda.fabrica_id == fabrica_id)
                .exists()
            )
        for c in consulta.yield_per(200):
            if (hash_alvo and c.cnpj_hash == hash_alvo) or any(
                alvo in normalizar(v)
                for v in (c.razao_social, c.nome_fantasia, c.grupo_economico, c.cidade)
            ):
                resultados.append(
                    {
                        "id": c.id,
                        "razao_social": c.razao_social,
                        "nome_fantasia": c.nome_fantasia,
                        "cnpj_cpf": c.cnpj_cpf,
                        "grupo_economico": c.grupo_economico,
                        "cidade": c.cidade,
                        "estado": c.estado,
                    }
                )
                if limite is not None and len(resultados) >= limite:
                    break
        return resultados

    def obter_dossie_cliente(
        self,
        cliente_id: int,
        data_referencia: Optional[date] = None,
        agrupar_rede: bool = True,
        fabrica_id: Optional[int] = None,
    ) -> Optional[Dict[str, Any]]:
        ref = data_referencia or hoje_comercial()

        cliente = self.db.query(Cliente).filter(Cliente.id == cliente_id).first()
        if not cliente:
            return None

        cliente_ids = [cliente.id]
        if agrupar_rede and cliente.grupo_economico:
            cliente_ids = IdentidadeCliente(self.db).fiscais(cliente.id)

        registros = (
            self.db.query(
                Venda.id.label("venda_id"),
                Venda.numero_pedido,
                Venda.cliente_id,
                Cliente.razao_social.label("cliente_nome"),
                Cliente.cnpj_cpf,
                Venda.data_venda,
                Venda.valor_total,
                Venda.nova_compra,
                Fabrica.id.label("fabrica_id"),
                Fabrica.nome_fantasia.label("fabrica_nome"),
                ItemVenda.produto_id,
                ItemVenda.quantidade,
                ItemVenda.preco_unitario,
                Produto.sku,
                Produto.nome.label("produto_nome"),
            )
            .select_from(Venda)
            .execution_options(incluir_ajustes_comissionados=True)
            .join(Cliente, Cliente.id == Venda.cliente_id)
            .outerjoin(ItemVenda, ItemVenda.venda_id == Venda.id)
            .outerjoin(Produto, Produto.id == ItemVenda.produto_id)
            .join(Fabrica, Fabrica.id == Venda.fabrica_id)
            .filter(
                Venda.cliente_id.in_(cliente_ids),
                Venda.data_venda <= ref,
                *([Venda.fabrica_id == fabrica_id] if fabrica_id is not None else []),
            )
            .order_by(Venda.data_venda.asc())
            .all()
        )

        regras = MotorRegras(self.db)
        registros_comerciais = regras.registros(
            [r for r in registros if r.nova_compra],
            cliente.id,
            ref,
            consolidar=agrupar_rede,
        )
        vendas_unicas = list({r.venda_id: r for r in registros}.values())
        ritmo = calcular_ritmo(vendas_unicas, ref)
        base_info = {
            "origem": {
                "fonte": "Cabeçalhos e itens dos pedidos importados",
                "referencia": ref.isoformat(),
                "escopo": "Rede comercial" if agrupar_rede else "Cadastro fiscal",
                "rede": (cliente.grupo_economico or "").strip() or None,
                "fabrica_id": fabrica_id,
                "inicio": min((r.data_venda for r in registros), default=None),
                "fim": max((r.data_venda for r in registros), default=None),
                "pedidos_sem_itens": [
                    origem_pedido(r)
                    for r in vendas_unicas
                    if r.nova_compra and r.produto_id is None
                ],
                "ajustes_comissionados": [
                    origem_pedido(r) for r in vendas_unicas if not r.nova_compra
                ],
            },
            "cliente_id": cliente.id,
            "razao_social": (
                (cliente.grupo_economico or cliente.razao_social)
                if agrupar_rede
                else cliente.razao_social
            ),
            "cadastros_fiscais": [
                {"id": c.id, "razao_social": c.razao_social, "cnpj_cpf": c.cnpj_cpf}
                for c in self.db.query(Cliente)
                .filter(Cliente.id.in_(cliente_ids))
                .order_by(Cliente.id)
            ],
            "cnpj_cpf": cliente.cnpj_cpf,
            "micro_regiao": cliente.micro_regiao,
            "grupo_economico": cliente.grupo_economico,
            "clientes_agrupados": len(cliente_ids),
            "ritmo_compras": ritmo,
            "comparacao_produtos": comparar_produtos(
                registros_comerciais, ref, ritmo["historico_suficiente"]
            ),
            "valor_comprado": round(
                sum({r.venda_id: r.valor_total for r in registros}.values()), 2
            ),
            "pedidos_emitidos": len({r.venda_id for r in registros if r.nova_compra}),
            "produtos_sem_confirmacao": self._analisar_produtos_sem_confirmacao(
                registros_comerciais
            ),
            "produtos_comprados": self._listar_produtos_comprados(registros_comerciais),
        }

        if not registros:
            return {
                **base_info,
                "mensagem": "Cliente sem registros de vendas para análise.",
                "resumo_fabricas": [],
                "sugestoes_reposicao": [],
                "produtos_em_abandono": [],
                "performance_yoy": None,
                "sugestoes_expansao_mix": [],
            }

        recomendacoes = self.colaborativo.recomendar_produtos_cliente(
            cliente_id, limite_produtos=10, fabrica_id=fabrica_id, data_referencia=ref
        )
        recomendacoes = [
            r
            for r in recomendacoes
            if not regras.bloqueada(
                cliente.id, r["fabrica_id"], ref, consolidar=agrupar_rede
            )
        ]
        compradas = {r.fabrica_id for r in registros if r.nova_compra}
        sugestoes_fabricas = {}
        for sugestao in recomendacoes:
            if sugestao["fabrica_id"] not in compradas:
                fid = sugestao["fabrica_id"]
                sugestoes_fabricas[fid] = {
                    "id": fid,
                    "nome": sugestao["fabrica"],
                    "motivo": "Produtos desta fábrica são comprados por redes de consumo semelhante.",
                }
        return {
            **base_info,
            "sugestoes_fabricas": list(sugestoes_fabricas.values()),
            "resumo_fabricas": self._analisar_fabricas(registros_comerciais, ref),
            "sugestoes_reposicao": self._analisar_reposicao(registros_comerciais, ref),
            "produtos_em_abandono": self._analisar_produtos_abandono(
                registros_comerciais, ref
            ),
            "performance_yoy": self._analisar_comparacao_anual(registros, ref),
            "sugestoes_expansao_mix": (
                recomendacoes[:4]
                if hasattr(self.colaborativo, "recomendar_produtos_cliente")
                else []
            ),
        }

    def _analisar_fabricas(self, registros: list, ref: date) -> List[Dict[str, Any]]:
        valores_por_fabrica = defaultdict(lambda: {"nome": "", "pedidos": {}})
        for r in registros:
            valores_por_fabrica[r.fabrica_id]["nome"] = r.fabrica_nome
            valores_por_fabrica[r.fabrica_id]["pedidos"][r.venda_id] = r.data_venda

        status_fabricas = []
        for fid, dados in valores_por_fabrica.items():
            datas = sorted(set(dados["pedidos"].values()))
            ultima_compra = datas[-1]
            dias_sem_comprar = (ref - ultima_compra).days

            if len(datas) > 1:
                intervalos = [
                    (datas[i] - datas[i - 1]).days for i in range(1, len(datas))
                ]
                ciclo_medio = int(sum(intervalos) / len(intervalos))
            else:
                ciclo_medio = 90

            limite_90d = ultima_compra + relativedelta(days=90)
            dias_para_vencer = ciclo_medio - dias_sem_comprar

            if dias_sem_comprar >= 90:
                status = "Inativo na Fábrica"
                gatilho = "ATRASADO"
            elif dias_sem_comprar >= ciclo_medio:
                status = "Ciclo Atrasado"
                gatilho = "ATRASADO"
            elif dias_sem_comprar + 7 >= ciclo_medio:
                status = "Janela de Recompra (7 dias)"
                gatilho = "PREVISAO_7_DIAS"
            else:
                status = "Ativo"
                gatilho = "REGULAR"

            status_fabricas.append(
                {
                    "fabrica_id": fid,
                    "fabrica": dados["nome"],
                    "ultima_compra": ultima_compra.strftime("%d/%m/%Y"),
                    "dias_sem_comprar": dias_sem_comprar,
                    "ciclo_medio_dias": ciclo_medio,
                    "dias_para_vencer": dias_para_vencer,
                    "data_limite_inatividade": limite_90d.strftime("%d/%m/%Y"),
                    "status": status,
                    "situacao_atividade": (
                        "Inativa" if dias_sem_comprar >= 90 else "Ativa"
                    ),
                    "situacao_recompra": (
                        "Histórico insuficiente para estimar o ciclo"
                        if len(datas) < 2
                        else (
                            f"Recompra atrasada há {dias_sem_comprar - ciclo_medio} dias"
                            if dias_sem_comprar > ciclo_medio
                            else "Dentro do ciclo de compra"
                        )
                    ),
                    "status_gatilho": gatilho,
                    "origem": {
                        "fonte": "Cabeçalhos dos pedidos importados",
                        "pedidos": list(
                            {
                                r.venda_id: origem_pedido(r)
                                for r in registros
                                if r.fabrica_id == fid and r.data_venda == ultima_compra
                            }.values()
                        ),
                    },
                    "risco_bloqueio_neste_mes": (
                        limite_90d.month == ref.month and limite_90d.year == ref.year
                    ),
                }
            )

        status_fabricas.sort(key=lambda x: x["dias_para_vencer"])
        return status_fabricas

    def _analisar_reposicao(self, registros: list, ref: date) -> List[Dict[str, Any]]:
        origens = origens_produtos(registros)
        sem_itens = ultimos_pedidos_sem_itens(registros)
        produtos_por_codigo = defaultdict(
            lambda: {"sku": "", "nome": "", "compras": []}
        )
        for r in registros:
            if r.produto_id is None:
                continue
            produtos_por_codigo[r.produto_id]["sku"] = r.sku
            produtos_por_codigo[r.produto_id]["nome"] = r.produto_nome
            produtos_por_codigo[r.produto_id]["fabrica_id"] = r.fabrica_id
            produtos_por_codigo[r.produto_id]["fabrica"] = r.fabrica_nome
            produtos_por_codigo[r.produto_id]["compras"].append(
                (r.data_venda, r.quantidade)
            )

        sugestoes = []
        for pid, dados in produtos_por_codigo.items():
            por_data = defaultdict(int)
            for data_compra, quantidade in dados["compras"]:
                por_data[data_compra] += quantidade
            compras = sorted(por_data.items())
            datas = [c[0] for c in compras]
            if len(datas) < 2:
                continue

            intervalos = [(datas[i] - datas[i - 1]).days for i in range(1, len(datas))]
            ciclo = int(sum(intervalos) / len(intervalos))
            ultima = datas[-1]
            if recompra_nao_confirmada(ultima, sem_itens.get(dados["fabrica_id"])):
                continue
            dias_desde_ultima = (ref - ultima).days
            atraso = dias_desde_ultima - ciclo

            if atraso >= -5 and dias_desde_ultima < (ciclo * 2):
                media_qtd = sum(c[1] for c in compras) / len(compras)
                sugestoes.append(
                    {
                        "produto_id": pid,
                        "sku": dados["sku"],
                        "nome": dados["nome"],
                        "ciclo_medio": ciclo,
                        "dias_desde_ultima": dias_desde_ultima,
                        "status": (
                            "Reposição Atrasada" if atraso > 0 else "Janela Ideal"
                        ),
                        "volume_habitual": round(float(media_qtd), 0),
                        "fabrica_id": dados["fabrica_id"],
                        "fabrica": dados["fabrica"],
                        "origem": origens[pid],
                    }
                )

        return sugestoes

    def _analisar_produtos_abandono(self, registros: list, ref: date) -> List[Dict[str, Any]]:
        origens = origens_produtos(registros)
        sem_confirmacao = {p['produto_id'] for p in self._analisar_produtos_sem_confirmacao(registros)}
        produtos_map = defaultdict(lambda: {"sku": "", "nome": "", "datas": []})
        for r in registros:
            if r.produto_id is None:
                continue
            produtos_map[r.produto_id]["sku"] = r.sku
            produtos_map[r.produto_id]["nome"] = r.produto_nome
            produtos_map[r.produto_id]["datas"].append(r.data_venda)
            produtos_map[r.produto_id]['fabrica_id'] = r.fabrica_id
            produtos_map[r.produto_id]['fabrica'] = r.fabrica_nome

        abandonados = []
        for pid, dados in produtos_map.items():
            if pid in sem_confirmacao:
                continue
            datas = sorted(set(dados["datas"]))
            if len(datas) < 3:
                continue

            intervalos = [(datas[i] - datas[i - 1]).days for i in range(1, len(datas))]
            ciclo = int(sum(intervalos) / len(intervalos))
            dias_sem_comprar = (ref - datas[-1]).days

            if dias_sem_comprar > (ciclo * 2.5) and dias_sem_comprar >= 60:
                abandonados.append(
                    {
                        "produto_id": pid,
                        "sku": dados["sku"],
                        "nome": dados["nome"],
                        "dias_parado": dias_sem_comprar,
                        "ciclo_habitual": ciclo,
                        "total_vezes_comprado": len(datas),
                        "fabrica_id": dados['fabrica_id'], "fabrica": dados['fabrica'],
                        "origem": origens[pid],
                    }
                )

        return abandonados

    @staticmethod
    def _listar_produtos_comprados(registros) -> List[Dict[str, Any]]:
        produtos: Dict[int, Dict[str, Any]] = {}
        for r in registros:
            if r.produto_id is None:
                continue
            p = produtos.setdefault(
                r.produto_id,
                {
                    "produto_id": r.produto_id,
                    "sku": r.sku,
                    "nome": r.produto_nome,
                    "fabrica_id": r.fabrica_id,
                    "fabrica": r.fabrica_nome,
                    "ultima_compra": r.data_venda,
                },
            )
            p["ultima_compra"] = max(p["ultima_compra"], r.data_venda)
        return sorted(
            produtos.values(),
            key=lambda p: (p["fabrica"] or "", p["nome"] or "", p["sku"] or ""),
        )

    @staticmethod
    def _analisar_produtos_sem_confirmacao(registros):
        origens = origens_produtos(registros)
        sem_itens = ultimos_pedidos_sem_itens(registros)
        ultimos = {}
        for r in registros:
            if r.produto_id is not None and (
                r.produto_id not in ultimos
                or r.data_venda > ultimos[r.produto_id].data_venda
            ):
                ultimos[r.produto_id] = r
        return [
            {
                "produto_id": pid,
                "sku": r.sku,
                "nome": r.produto_nome,
                "fabrica_id": r.fabrica_id,
                "fabrica": r.fabrica_nome,
                "ultima_compra_conhecida": r.data_venda.isoformat(),
                "pedido_sem_itens": sem_itens[r.fabrica_id].isoformat(),
                "origem": origens[pid],
                "pedidos_sem_itens": list(
                    {
                        p.venda_id: origem_pedido(p)
                        for p in registros
                        if p.produto_id is None
                        and p.fabrica_id == r.fabrica_id
                        and p.data_venda > r.data_venda
                    }.values()
                ),
                "mensagem": "Recompra não confirmada: há pedido posterior sem itens registrados na base. Confira a importação.",
            }
            for pid, r in ultimos.items()
            if recompra_nao_confirmada(r.data_venda, sem_itens.get(r.fabrica_id))
        ]

    def _analisar_comparacao_anual(self, registros: list, ref: date) -> Dict[str, Any]:
        mes_recente_inicio = (ref.replace(day=1) - relativedelta(days=1)).replace(day=1)
        ano_anterior_inicio = mes_recente_inicio - relativedelta(years=1)

        vendas_unicas = {}
        for r in registros:
            vendas_unicas[r.venda_id] = (r.data_venda, r.valor_total)

        fat_recente = sum(
            valor
            for data_v, valor in vendas_unicas.values()
            if data_v.year == mes_recente_inicio.year
            and data_v.month == mes_recente_inicio.month
        )

        fat_anterior = sum(
            valor
            for data_v, valor in vendas_unicas.values()
            if data_v.year == ano_anterior_inicio.year
            and data_v.month == ano_anterior_inicio.month
        )

        variacao = (
            ((fat_recente - fat_anterior) / fat_anterior * 100)
            if fat_anterior > 0
            else 0.0
        )

        return {
            "periodo_recente": mes_recente_inicio.strftime("%m/%Y"),
            "periodo_comparado": ano_anterior_inicio.strftime("%m/%Y"),
            "faturamento_recente": round(float(fat_recente), 2),
            "faturamento_ano_anterior": round(float(fat_anterior), 2),
            "crescimento_pct": round(float(variacao), 2),
        }

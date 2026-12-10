from src.backend.app.services.datas import hoje_comercial

"""Indicadores e alertas calculados a partir das vendas, incluindo pedidos sem itens."""
from collections import defaultdict
import hashlib
from types import SimpleNamespace
from datetime import date
from dateutil.relativedelta import relativedelta
from sqlalchemy import func
from src.backend.app.services.identidade_cliente import IdentidadeCliente
from src.backend.app.services.regras_service import MotorRegras
from src.backend.app.services.evidencia_produtos import recompra_nao_confirmada
from src.backend.app.models import Cliente, Fabrica, Venda, Vendedor, Produto, ItemVenda


class ServicoComercial:
    def __init__(self, db):
        self.db = db
        self.identidade = IdentidadeCliente(db)

    def painel(self, mes=None, vendedor_id=None, fabrica_id=None):
        ref = hoje_comercial()
        todas = (
            self.db.query(
                Venda.id,
                Venda.data_venda,
                Venda.cliente_id,
                Venda.fabrica_id,
                Venda.vendedor_id,
                Venda.valor_total,
                Venda.nova_compra,
            )
            .execution_options(incluir_ajustes_comissionados=True)
            .filter(Venda.data_venda <= ref)
            .order_by(Venda.data_venda, Venda.id)
            .all()
        )
        fiscal_por_venda = {v.id: v.cliente_id for v in todas}
        todas = [
            SimpleNamespace(
                **{**v._mapping, "cliente_id": self.identidade.id(v.cliente_id)}
            )
            for v in todas
        ]
        mes = mes or (
            todas[-1].data_venda.strftime("%Y-%m") if todas else ref.strftime("%Y-%m")
        )
        inicio = date.fromisoformat(mes + "-01")
        fim = inicio + relativedelta(months=1)
        vendas = [
            v
            for v in todas
            if inicio <= v.data_venda < fim
            and (vendedor_id is None or v.vendedor_id == vendedor_id)
            and (fabrica_id is None or v.fabrica_id == fabrica_id)
        ]
        anteriores = [
            v
            for v in todas
            if inicio - relativedelta(months=1) <= v.data_venda < inicio
            and (vendedor_id is None or v.vendedor_id == vendedor_id)
            and (fabrica_id is None or v.fabrica_id == fabrica_id)
        ]
        clientes = self.identidade.clientes
        fabricas = {f.id: f for f in self.db.query(Fabrica).all()}
        primeira, primeira_fabrica, ultima, reativados = {}, {}, {}, set()
        ids_vendas = {v.id for v in vendas}
        for venda in todas:
            if not venda.nova_compra:
                continue
            primeira.setdefault(venda.cliente_id, venda)
            primeira_fabrica.setdefault((venda.cliente_id, venda.fabrica_id), venda)
            if (
                venda.id in ids_vendas
                and venda.cliente_id in ultima
                and (venda.data_venda - ultima[venda.cliente_id]).days >= 90
            ):
                reativados.add(venda.cliente_id)
            ultima[venda.cliente_id] = venda.data_venda
        compras = [v for v in vendas if v.nova_compra]
        ajustes = [v for v in vendas if not v.nova_compra]
        atendidos = {v.cliente_id for v in compras}
        aberturas = [v for v in primeira_fabrica.values() if v.id in ids_vendas]
        novos = sum(v.id in ids_vendas for v in primeira.values())
        ids_com_itens = {
            r[0]
            for r in self.db.query(ItemVenda.venda_id)
            .filter(ItemVenda.venda_id.in_([v.id for v in vendas]))
            .distinct()
        }
        total = sum(v.valor_total for v in vendas)
        mensal, fat_clientes, fat_fabricas, fat_anteriores = (
            defaultdict(float),
            defaultdict(float),
            defaultdict(float),
            defaultdict(float),
        )
        for v in todas:
            if (vendedor_id is None or v.vendedor_id == vendedor_id) and (
                fabrica_id is None or v.fabrica_id == fabrica_id
            ):
                mensal[v.data_venda.strftime("%Y-%m")] += v.valor_total
        for v in vendas:
            fat_clientes[v.cliente_id] += v.valor_total
            fat_fabricas[v.fabrica_id] += v.valor_total
        for v in anteriores:
            fat_anteriores[v.fabrica_id] += v.valor_total
        regioes = defaultdict(float)
        for v in vendas:
            c = clientes[fiscal_por_venda[v.id]]
            regioes[
                (
                    c.micro_regiao or "Região não identificada",
                    c.estado or "UF não informada",
                )
            ] += v.valor_total
        produtos = []
        if vendas:
            linhas = (
                self.db.query(
                    Produto.id,
                    Produto.nome,
                    Produto.sku,
                    Produto.fabrica_id,
                    func.sum(ItemVenda.quantidade).label("qtd"),
                    func.sum(ItemVenda.quantidade * ItemVenda.preco_unitario).label(
                        "valor"
                    ),
                )
                .join(ItemVenda, ItemVenda.produto_id == Produto.id)
                .filter(ItemVenda.venda_id.in_([v.id for v in vendas]))
                .group_by(Produto.id, Produto.nome, Produto.sku, Produto.fabrica_id)
                .order_by(
                    func.sum(ItemVenda.quantidade * ItemVenda.preco_unitario).desc()
                )
                .limit(10)
                .all()
            )
            produtos = [
                {
                    "id": r.id,
                    "nome": r.nome,
                    "sku": r.sku,
                    "quantidade": int(r.qtd),
                    "fabrica_id": r.fabrica_id,
                    "fabrica": fabricas[r.fabrica_id].nome_fantasia,
                    "valor": round(float(r.valor), 2),
                }
                for r in linhas
            ]
        meses = [
            (inicio - relativedelta(months=i)).strftime("%Y-%m")
            for i in range(11, -1, -1)
        ]
        return {
            "mes": mes,
            "indicadores": {
                "venda_total": round(total, 2),
                "pedidos_emitidos": len(compras),
                "ajustes_comissionados_valor": round(
                    sum(v.valor_total for v in ajustes), 2
                ),
                "ajustes_comissionados_registros": len(ajustes),
                "clientes_atendidos": len(atendidos),
                "ticket_medio": (
                    round(sum(v.valor_total for v in compras) / len(compras), 2)
                    if compras
                    else 0
                ),
                "clientes_novos": novos,
                "aberturas_cliente_fabrica": len(aberturas),
                "clientes_reativados": len(reativados),
                "pedidos_sem_itens": sum(v.id not in ids_com_itens for v in compras),
            },
            "faturamento_mensal": [
                {"mes": m, "valor": round(mensal[m], 2)} for m in meses
            ],
            "clientes": [
                {"id": c, "nome": self.identidade.nome(c), "valor": round(valor, 2)}
                for c, valor in sorted(
                    fat_clientes.items(), key=lambda p: p[1], reverse=True
                )[:5]
            ],
            "fabricas": [
                {
                    "id": f,
                    "nome": fabricas[f].nome_fantasia,
                    "valor": round(valor, 2),
                    "variacao_pct": (
                        round((valor / fat_anteriores[f] - 1) * 100, 1)
                        if fat_anteriores[f]
                        else None
                    ),
                }
                for f, valor in sorted(
                    fat_fabricas.items(), key=lambda p: p[1], reverse=True
                )[:10]
            ],
            "produtos": produtos,
            "regioes": [
                {"nome": r, "uf": uf, "valor": round(valor, 2)}
                for (r, uf), valor in sorted(
                    regioes.items(), key=lambda p: p[1], reverse=True
                )
            ],
            "aberturas": [
                {
                    "cliente_id": v.cliente_id,
                    "cliente": self.identidade.nome(v.cliente_id),
                    "fabrica": fabricas[v.fabrica_id].nome_fantasia,
                    "data": v.data_venda.isoformat(),
                    "novo_no_escritorio": primeira[v.cliente_id].id == v.id,
                }
                for v in aberturas
            ],
            "fabricas_quentes": [
                {
                    "nome": fabricas[f].nome_fantasia,
                    "crescimento": round((valor / fat_anteriores[f] - 1) * 100, 1),
                }
                for f, valor in fat_fabricas.items()
                if fat_anteriores[f] and valor > fat_anteriores[f]
            ],
        }

    def alertas(self, vendedor_id=None, fabrica_id=None):
        ref = hoje_comercial()
        vendas = (
            self.db.query(
                Venda.id,
                Venda.numero_pedido,
                Venda.cliente_id,
                Venda.fabrica_id,
                Venda.data_venda,
                Venda.vendedor_id,
                Venda.valor_total,
            )
            .filter(Venda.data_venda <= ref)
            .order_by(Venda.data_venda, Venda.id)
            .all()
        )
        originais = {v.id: v for v in vendas}
        vendas = [
            SimpleNamespace(
                **{**v._mapping, "cliente_id": self.identidade.id(v.cliente_id)}
            )
            for v in vendas
        ]
        inicio_volume = ref - relativedelta(months=12)
        volume_cliente, volume_fabrica = defaultdict(float), defaultdict(float)
        for v in vendas:
            if v.data_venda > inicio_volume:
                volume_cliente[v.cliente_id] += v.valor_total
                volume_fabrica[(v.cliente_id, v.fabrica_id)] += v.valor_total
        regras = MotorRegras(self.db, self.identidade)
        elegiveis = [
            v for v in vendas if not regras.bloqueada(v.cliente_id, v.fabrica_id, ref)
        ]
        atendidos_fabrica = {
            v.cliente_id for v in elegiveis if v.fabrica_id == fabrica_id
        }
        clientes_elegiveis = {v.cliente_id for v in elegiveis}
        fabricas = {f.id: f for f in self.db.query(Fabrica).all()}
        por_cliente, por_fabrica, por_produto = (
            defaultdict(list),
            defaultdict(list),
            defaultdict(dict),
        )
        for v in vendas:
            por_cliente[v.cliente_id].append(v)
        for v in elegiveis:
            por_fabrica[(v.cliente_id, v.fabrica_id)].append(v)
        itens = (
            self.db.query(
                Venda.cliente_id,
                Venda.data_venda,
                Venda.vendedor_id,
                Venda.id,
                ItemVenda.produto_id,
                Produto.nome,
                Produto.sku,
                Produto.fabrica_id,
            )
            .select_from(Venda)
            .join(ItemVenda, ItemVenda.venda_id == Venda.id)
            .join(Produto, Produto.id == ItemVenda.produto_id)
            .filter(Venda.data_venda <= ref)
            .distinct()
            .order_by(Venda.data_venda, Venda.id)
            .all()
        )
        for r in itens:
            cid = self.identidade.id(r.cliente_id)
            if regras.bloqueada(cid, r.fabrica_id, ref):
                continue
            pid = regras.produto(r.produto_id, cid, ref, r.data_venda)
            p = regras.produtos[pid] if pid != r.produto_id else r
            meta = SimpleNamespace(
                **{**r._mapping, "produto_id": pid, "sku": p.sku, "nome": p.nome}
            )
            por_produto[(cid, pid)][r.data_venda] = meta
        resultado = []
        sem_itens = {}
        ids_sem_itens = {
            r[0]
            for r in self.db.query(Venda.id).filter(
                Venda.data_venda <= ref, ~Venda.itens.any()
            )
        }
        for v in vendas:
            if v.id in ids_sem_itens:
                sem_itens[(v.cliente_id, v.fabrica_id)] = v.data_venda
        filtro_fabrica = fabrica_id

        def adicionar(
            tipo,
            cliente_id,
            descricao,
            dias,
            prioridade,
            venda,
            fabrica_id=None,
            produto_id=None,
        ):
            resultado.append(
                {
                    "id": f"{tipo}:{cliente_id}:{fabrica_id or 0}:{produto_id or 0}",
                    "tipo": tipo,
                    "cliente_id": cliente_id,
                    "cliente": self.identidade.nome(cliente_id),
                    "descricao": descricao,
                    "dias": dias,
                    "prioridade": prioridade,
                    "fabrica_id": fabrica_id,
                    "produto_id": produto_id,
                    "vendedor_id": regras.vendedor(cliente_id, fabrica_id, ref),
                    "_evidencia_id": venda.id,
                    "referencia": venda.data_venda.isoformat(),
                }
            )

        for cid, historico in por_cliente.items():
            if cid not in clientes_elegiveis:
                continue
            ultima = historico[-1]
            dias = (ref - ultima.data_venda).days
            if len(historico) == 1 and 14 <= dias < 90:
                adicionar(
                    "SEGUNDO_PEDIDO",
                    cid,
                    "Contatar cliente após a primeira compra registrada na base. Confira o histórico disponível.",
                    dias,
                    2,
                    ultima,
                )
            if dias >= 90:
                adicionar(
                    "CLIENTE_INATIVO",
                    cid,
                    "Cliente sem pedidos há pelo menos 90 dias.",
                    dias,
                    1,
                    ultima,
                )
        for (cid, fid), historico in por_fabrica.items():
            ultima = historico[-1]
            dias = (ref - ultima.data_venda).days
            if dias >= 76:
                adicionar(
                    "FABRICA_INATIVA" if dias >= 90 else "FABRICA_EM_RISCO",
                    cid,
                    f"{fabricas[fid].nome_fantasia}: "
                    + (
                        "inativa."
                        if dias >= 90
                        else f"inatividade em {90 - dias} dias."
                    ),
                    dias,
                    1 if dias >= 90 else 2,
                    ultima,
                    fabrica_id=fid,
                )
        for (cid, pid), compras in por_produto.items():
            datas = sorted(compras)
            if recompra_nao_confirmada(
                datas[-1], sem_itens.get((cid, compras[datas[-1]].fabrica_id))
            ):
                continue
            if len(datas) < 2:
                continue
            ciclo = max(
                1,
                sum((b - a).days for a, b in zip(datas, datas[1:])) / (len(datas) - 1),
            )
            dias = (ref - datas[-1]).days
            if dias >= max(30, ciclo * 1.5):
                meta = compras[datas[-1]]
                adicionar(
                    "PRODUTO_EM_RISCO",
                    cid,
                    f"{fabricas[meta.fabrica_id].nome_fantasia} · Código {meta.sku} · {meta.nome}: {dias} dias sem comprar (ciclo médio {ciclo:.0f} dias).",
                    dias,
                    1 if dias >= ciclo * 2.5 else 2,
                    meta,
                    produto_id=pid,
                    fabrica_id=meta.fabrica_id,
                )
        assinaturas = defaultdict(list)
        for a in resultado:
            assinaturas[a["cliente_id"]].append(
                f"{a['id']}:{a['referencia']}:{a['prioridade']}"
            )
        assinaturas = {
            cid: hashlib.sha256("|".join(sorted(sinais)).encode()).hexdigest()
            for cid, sinais in assinaturas.items()
        }
        for a in resultado:
            a["assinatura"] = assinaturas[a["cliente_id"]]
        resultado = [
            a
            for a in resultado
            if (vendedor_id is None or a["vendedor_id"] == vendedor_id)
            and (
                filtro_fabrica is None
                or (
                    a["fabrica_id"] == filtro_fabrica
                    if a["fabrica_id"] is not None
                    else a["cliente_id"] in atendidos_fabrica
                )
            )
        ]

        evidencia = {a["id"]: originais[a.pop("_evidencia_id")] for a in resultado}
        fiscais = {
            c.id: c
            for c in self.db.query(Cliente).filter(
                Cliente.id.in_({v.cliente_id for v in evidencia.values()})
            )
        }
        for a in resultado:
            v = evidencia.get(a["id"])
            cid, fid = a["cliente_id"], a["fabrica_id"]
            a["volume_cliente_12m"] = round(
                (
                    volume_cliente[cid]
                    if filtro_fabrica is None
                    else volume_fabrica[(cid, filtro_fabrica)]
                ),
                2,
            )
            a["volume_fabrica_12m"] = (
                round(volume_fabrica[(cid, fid)], 2) if fid is not None else None
            )
            if v:
                c = fiscais[v.cliente_id]
                a["origem"] = {
                    "fonte": (
                        "Itens dos pedidos importados"
                        if a["produto_id"]
                        else "Cabeçalhos dos pedidos importados"
                    ),
                    "referencia": ref.isoformat(),
                    "rede": self.identidade.clientes[a["cliente_id"]].grupo_economico,
                    "pedidos": [
                        {
                            "venda_id": v.id,
                            "pedido": v.numero_pedido,
                            "data": v.data_venda.isoformat(),
                            "cliente_id": c.id,
                            "cliente": c.razao_social,
                            "cnpj_cpf": c.cnpj_cpf,
                            "fabrica": fabricas[v.fabrica_id].nome_fantasia,
                        }
                    ],
                }
        return sorted(
            resultado, key=lambda a: (a["prioridade"], -a["dias"], a["cliente_id"])
        )

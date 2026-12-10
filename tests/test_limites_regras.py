"""Valores imediatamente antes e depois dos limites temporais das regras de negócio."""
from datetime import date, timedelta
from types import SimpleNamespace

import pytest

from src.backend.app.models import Cliente, Fabrica, ItemVenda, Produto, Venda
from src.backend.app.services.cliente_service import ClienteService
from src.backend.app.services.comercial_service import ServicoComercial


REF = date(2026, 11, 11)


def registros(*dias_atras, produto_id=1):
    """Um item do mesmo produto em cada pedido, com a última compra no último valor."""
    return [SimpleNamespace(venda_id=i, numero_pedido=str(i), data_venda=REF - timedelta(days=d),
                            fabrica_id=1, fabrica_nome="Fábrica A", produto_id=produto_id,
                            sku="SKU-1", produto_nome="Produto A", quantidade=10, preco_unitario=5)
            for i, d in enumerate(dias_atras, 1)]


# RN05: fábrica inativa a partir de 90 dias sem compra.
@pytest.mark.parametrize("dias, situacao", [(89, "Ativa"), (90, "Inativa")])
def test_inatividade_da_fabrica_no_limite_de_90_dias(db_session, dias, situacao):
    fabrica = ClienteService(db_session)._analisar_fabricas(registros(dias + 30, dias), REF)[0]
    assert fabrica["dias_sem_comprar"] == dias
    assert fabrica["situacao_atividade"] == situacao


# RN06: reposição de 5 dias antes do ciclo até antes do dobro do ciclo (ciclo de 30 dias).
@pytest.mark.parametrize("dias, status", [
    (24, None), (25, "Janela Ideal"), (31, "Reposição Atrasada"), (60, None)])
def test_reposicao_nos_limites_do_ciclo(db_session, dias, status):
    sugestoes = ClienteService(db_session)._analisar_reposicao(registros(dias + 30, dias), REF)
    assert [s["status"] for s in sugestoes] == ([status] if status else [])
    if status:
        assert sugestoes[0]["ciclo_medio"] == 30


# RN07: abandono exige 3 datas, 60 dias e mais de 2,5 vezes o ciclo.
@pytest.mark.parametrize("compras, esperado", [
    ((99, 79, 59), False),   # ciclo 20: passa de 2,5x (50), mas não chega a 60 dias
    ((100, 80, 60), True),   # ciclo 20: exatamente 60 dias
    ((135, 105, 75), False),  # ciclo 30: exatamente 2,5x não basta
    ((136, 106, 76), True),  # ciclo 30: acima de 2,5x
    ((230, 200), False),     # apenas duas datas de compra
])
def test_abandono_de_produto_nos_limites(db_session, compras, esperado):
    abandonados = ClienteService(db_session)._analisar_produtos_abandono(registros(*compras), REF)
    assert bool(abandonados) is esperado


@pytest.fixture(autouse=True)
def data_fixa(monkeypatch):
    monkeypatch.setattr("src.backend.app.services.comercial_service.hoje_comercial", lambda: REF)


def alertas(db, *pedidos, ciclo_produto=None):
    """Cria um cliente com pedidos (dias atrás) e devolve os tipos de alerta gerados."""
    cliente = Cliente(razao_social="Cliente limite")
    fabrica = Fabrica(nome_fantasia="Fábrica limite")
    db.add_all([cliente, fabrica])
    db.flush()
    produto = Produto(sku="SKU-L", nome="Produto limite", fabrica_id=fabrica.id)
    db.add(produto)
    db.flush()
    for numero, dias in enumerate(pedidos, 1):
        venda = Venda(cliente_id=cliente.id, fabrica_id=fabrica.id, numero_pedido=str(numero),
                      data_venda=REF - timedelta(days=dias), valor_total=100)
        db.add(venda)
        db.flush()
        if ciclo_produto:
            db.add(ItemVenda(venda_id=venda.id, produto_id=produto.id, quantidade=1, preco_unitario=100))
    db.commit()
    return {a["tipo"] for a in ServicoComercial(db).alertas()}


# Alerta da fábrica: aviso a partir de 76 dias e inatividade a partir de 90 dias.
@pytest.mark.parametrize("dias, tipo", [
    (75, None), (76, "FABRICA_EM_RISCO"), (89, "FABRICA_EM_RISCO"), (90, "FABRICA_INATIVA")])
def test_alerta_de_fabrica_nos_limites(db_session, dias, tipo):
    tipos = alertas(db_session, dias + 10, dias) & {"FABRICA_EM_RISCO", "FABRICA_INATIVA"}
    assert tipos == ({tipo} if tipo else set())


# Cliente com um único pedido: contato entre 14 e 89 dias; com 90 dias passa a inativo.
@pytest.mark.parametrize("dias, segundo_pedido, inativo", [
    (13, False, False), (14, True, False), (89, True, False), (90, False, True)])
def test_sinal_de_segundo_pedido_nos_limites(db_session, dias, segundo_pedido, inativo):
    tipos = alertas(db_session, dias)
    assert ("SEGUNDO_PEDIDO" in tipos) is segundo_pedido
    assert ("CLIENTE_INATIVO" in tipos) is inativo


# RN08: produto em risco a partir do maior valor entre 30 dias e 1,5 vez o ciclo.
@pytest.mark.parametrize("ciclo, dias, em_risco", [
    (10, 29, False), (10, 30, True),   # ciclo curto: vale o mínimo de 30 dias
    (40, 59, False), (40, 60, True),   # ciclo longo: vale 1,5 x 40 = 60 dias
])
def test_produto_em_risco_nos_limites(db_session, ciclo, dias, em_risco):
    tipos = alertas(db_session, dias + ciclo, dias, ciclo_produto=ciclo)
    assert ("PRODUTO_EM_RISCO" in tipos) is em_risco

import pandas as pd
import pytest

from src.backend.app.models import Fabrica, Produto, Venda
from src.backend.app.services.excel_service import ServicoImportacaoPlanilhas


@pytest.fixture(autouse=True)
def ibge_sem_rede(monkeypatch):
    from src.backend.app.services.ibge_service import ServicoRegioesIBGE
    monkeypatch.setattr(ServicoRegioesIBGE, "obter_regiao_imediata", lambda cidade, uf: None)


def cabecalho(pedido, fabrica="Fábrica A", cnpj="11111111000111", cliente="Cliente Alfa"):
    return {"pedido": pedido, "fabrica": fabrica, "cliente": cliente, "cnpj_cpf": cnpj, "data": "01/08/2026",
            "valor_total": 100, "cidade": "Indaial", "estado": "SC", "vendedor": "Ana", "rede": ""}


def item(pedido, sku):
    return {"pedido": pedido, "sku": sku, "nome_produto": f"Produto {sku}", "quantidade": 1, "preco_unitario": 10}


@pytest.fixture
def base(db_session):
    """Seis pedidos da Fábrica A e três da Fábrica B, que não podem entrar no cálculo da Fábrica A."""
    cestas_a = {"1": ["A1", "A2"], "2": ["A1", "A2"], "3": ["A1", "A3"], "4": ["A3"], "5": ["A4"], "6": ["A4"]}
    cestas_b = {"7": ["B1", "B2"], "8": ["B1", "B2"], "9": ["B1", "B2"]}
    cab = [cabecalho(p, "Fábrica A", cnpj="11111111000111" if p == "1" else "22222222000122",
                     cliente="Cliente Alfa" if p == "1" else "Cliente Beta") for p in cestas_a]
    cab += [cabecalho(p, "Fábrica B") for p in cestas_b]
    itens = [item(p, s) for p, skus in {**cestas_a, **cestas_b}.items() for s in skus]
    ServicoImportacaoPlanilhas(db_session)._validar_e_salvar(pd.DataFrame(cab), pd.DataFrame(itens))
    produtos = {p.sku: p.id for p in db_session.query(Produto)}
    # O pedido 1 é do Cliente Alfa, que também comprou da Fábrica B.
    cliente_id = db_session.query(Venda).filter_by(numero_pedido="1").one().cliente_id
    return produtos, cliente_id


def consultar(client, token, ids, **params):
    return client.post("/api/v1/clientes/cross-selling", json=ids, params=params,
                       headers={"Authorization": f"Bearer {token}"})


def test_compras_conjuntas_usa_somente_pedidos_da_fabrica_e_informa_as_medidas(client, token_admin, base):
    produtos, cliente_id = base
    resposta = consultar(client, token_admin, [produtos["A1"]], cliente_id=cliente_id)
    assert resposta.status_code == 200
    sugestoes = resposta.json()
    assert [s["sku"] for s in sugestoes] == ["A2"]  # A3 tem lift 1 e fica fora
    a2 = sugestoes[0]
    assert a2["fabrica"] == "Fábrica A"
    assert a2["pedidos_analisados"] == 6
    assert a2["pedidos_com_antecedente"] == 3
    assert a2["ocorrencias_conjuntas"] == 2
    assert a2["suporte_pct"] == 33.3
    assert a2["confianca_pct"] == 66.7
    assert a2["lift"] == 2.0
    assert all(s["fabrica"] == "Fábrica A" for s in sugestoes)


def test_compras_conjuntas_aceita_qualquer_produto_selecionado_como_antecedente(client, token_admin, base):
    produtos, _ = base
    sugestoes = consultar(client, token_admin, [produtos["A2"], produtos["A3"]]).json()
    assert [s["sku"] for s in sugestoes] == ["A1"]
    assert sugestoes[0]["pedidos_com_antecedente"] == 4
    assert sugestoes[0]["ocorrencias_conjuntas"] == 3


@pytest.mark.parametrize("quantidade", [0, 21])
def test_compras_conjuntas_exige_de_1_a_20_produtos(client, token_admin, base, quantidade):
    produtos, _ = base
    ids = [produtos["A1"]] * quantidade
    assert consultar(client, token_admin, ids).status_code == 422


def test_compras_conjuntas_rejeita_produtos_de_fabricas_diferentes(client, token_admin, base):
    produtos, _ = base
    resposta = consultar(client, token_admin, [produtos["A1"], produtos["B1"]])
    assert resposta.status_code == 422
    assert "única fábrica" in resposta.json()["detail"]


def test_compras_conjuntas_rejeita_produto_inexistente_e_exige_login(client, token_admin, base):
    assert consultar(client, token_admin, [999999]).status_code == 422
    assert client.post("/api/v1/clientes/cross-selling", json=[1]).status_code == 401


def test_compras_conjuntas_exige_cinco_pedidos_da_fabrica(client, token_admin, base):
    produtos, _ = base
    assert consultar(client, token_admin, [produtos["B1"]]).json() == []


def test_dossie_lista_os_produtos_comprados_para_selecao(client, token_admin, base, db_session):
    _, cliente_id = base
    resposta = client.get(f"/api/v1/clientes/{cliente_id}", params={"agrupar_rede": False},
                          headers={"Authorization": f"Bearer {token_admin}"})
    assert resposta.status_code == 200
    comprados = resposta.json()["produtos_comprados"]
    fabrica_a = db_session.query(Fabrica).filter_by(nome_fantasia="Fábrica A").one()
    assert {(p["sku"], p["fabrica_id"]) for p in comprados if p["fabrica"] == "Fábrica A"} == {
        ("A1", fabrica_a.id), ("A2", fabrica_a.id)}
    assert {p["sku"] for p in comprados} >= {"A1", "A2", "B1", "B2"}

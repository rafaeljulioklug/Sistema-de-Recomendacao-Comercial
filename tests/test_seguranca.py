import pytest
from datetime import timedelta
from src.backend.app.core.security import (
    gerar_hash_senha,
    verificar_senha,
    encriptar_dado,
    decriptar_dado,
    criar_token_acesso,
    decodificar_token_acesso,
    gerar_token_aprovacao,
    validar_token_aprovacao,
    gerar_indice_documento,
)


def test_hash_e_verificacao_senha():
    senha = "SenhaForteSegura@2026"
    hash_senha = gerar_hash_senha(senha)
    assert hash_senha != senha
    assert verificar_senha(senha, hash_senha) is True
    assert verificar_senha("SenhaIncorreta", hash_senha) is False


def test_limite_bcrypt_72_bytes():
    senha_longa = "a" * 150
    hash_senha = gerar_hash_senha(senha_longa)
    assert verificar_senha(senha_longa, hash_senha) is True


def test_criptografia_simetrica_fernet():
    texto_original = "Supermercado Exemplo LTDA - CNPJ 12.345.678/0001-90"
    cifrado = encriptar_dado(texto_original)
    assert cifrado != texto_original
    decifrado = decriptar_dado(cifrado)
    assert decifrado == texto_original


def test_blind_index_determinismo_e_higienizacao():
    # Deve gerar o mesmo hash independente de pontos, traços ou barras
    cnpj_formatado = "12.345.678/0001-99"
    cnpj_limpo = "12345678000199"
    
    hash_1 = gerar_indice_documento(cnpj_formatado)
    hash_2 = gerar_indice_documento(cnpj_limpo)
    
    assert hash_1 == hash_2
    assert len(hash_1) == 64  # SHA256 hex
    assert gerar_indice_documento(None) is None


def test_jwt_expiracao_e_adulteracao():
    payload = {"sub": "teste@empresa.com", "perfil": "vendedor"}
    token = criar_token_acesso(payload, expira_em=timedelta(minutes=5))
    decodificado = decodificar_token_acesso(token)
    assert decodificado["sub"] == "teste@empresa.com"
    
    token_invalido = token[:-4] + "fake"
    assert decodificar_token_acesso(token_invalido) is None


def test_token_aprovacao_email():
    usuario_id = 42
    token = gerar_token_aprovacao(usuario_id)
    assert validar_token_aprovacao(token, max_horas=1) == usuario_id

    with pytest.raises(ValueError, match="inválido"):
        validar_token_aprovacao(token + "corrompido")


def _token(client, email, senha):
    return {"Authorization": "Bearer " + client.post("/api/v1/auth/login", data={"username": email, "password": senha}).json()["access_token"]}


def test_admin_define_perfil_vendedor_e_carteira(client, db_session, usuario_admin):
    from src.backend.app.models import Usuario, Vendedor
    from src.backend.app.core.security import gerar_hash_senha
    ana = Vendedor(nome="Ana")
    novo = Usuario(nome="Novo", email="novo@teste.com", senha_hash=gerar_hash_senha("senha123"), perfil="admin", aprovado=True)
    db_session.add_all([ana, novo]); db_session.commit()
    admin = _token(client, "admin@teste.com", "admin123")
    rota = f"/api/v1/auth/usuarios/{novo.id}/acesso"

    assert client.put(rota, json={"perfil": "vendedor"}, headers=admin).status_code == 422
    assert client.put(rota, json={"perfil": "vendedor", "vendedor_id": 999}, headers=admin).status_code == 404
    resposta = client.put(rota, json={"perfil": "vendedor", "vendedor_id": ana.id}, headers=admin)
    assert resposta.status_code == 200 and resposta.json()["vendedor_id"] == ana.id

    sessao = client.post("/api/v1/auth/login", data={"username": "novo@teste.com", "password": "senha123"}).json()
    assert sessao["usuario_perfil"] == "vendedor" and sessao["usuario_vendedor_id"] == ana.id
    vendedor = {"Authorization": "Bearer " + sessao["access_token"]}
    assert client.get("/api/v1/auth/me", headers=vendedor).json()["vendedor_id"] == ana.id
    assert client.put(rota, json={"perfil": "admin"}, headers=vendedor).status_code == 403

    assert client.put(rota, json={"perfil": "gestor", "vendedor_id": ana.id}, headers=admin).json()["vendedor_id"] is None


def test_admin_nao_altera_o_proprio_perfil(client, usuario_admin):
    admin = _token(client, "admin@teste.com", "admin123")
    assert client.put(f"/api/v1/auth/usuarios/{usuario_admin.id}/acesso", json={"perfil": "gestor"}, headers=admin).status_code == 400

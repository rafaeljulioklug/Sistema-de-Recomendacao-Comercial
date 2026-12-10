from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import HTMLResponse
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session

from src.backend.app.core.config import configuracoes
from src.backend.app.core.database import get_db
from src.backend.app.core.security import (
    gerar_token_aprovacao,
    validar_token_aprovacao,
)
from src.backend.app.schemas.auth import (
    AcessoUsuarioRequest,
    LoginRequest,
    RegistroUsuarioRequest,
    TokenResponse,
)
from src.backend.app.services.auth_service import ServicoAutenticacao
from src.backend.app.services.email_service import ServicoEmail
from src.backend.app.api.deps import obter_usuario_administrador, get_usuario_atual
from src.backend.app.models import Usuario, Vendedor
import logging

router = APIRouter(prefix="/auth", tags=["Autenticação"])
servico_email = ServicoEmail()


@router.post("/login", response_model=TokenResponse)
def login(
    formulario: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db),
):
    servico = ServicoAutenticacao(db_session=db)
    usuario = servico.autenticar(
        email=formulario.username, senha_plana=formulario.password
    )

    if not usuario:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="E-mail ou senha incorretos, ou cadastro ainda pendente de aprovação.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return servico.gerar_sessao(usuario)


@router.post("/registrar", status_code=status.HTTP_201_CREATED)
async def registrar_usuario(
    dados: RegistroUsuarioRequest,
    db: Session = Depends(get_db),
):
    servico = ServicoAutenticacao(db_session=db)

    try:
        novo_usuario = servico.criar_usuario(
            nome=dados.nome,
            email=dados.email,
            senha_plana=dados.senha,
            perfil="vendedor",
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))

    token = gerar_token_aprovacao(novo_usuario.id)

    email_destino = getattr(configuracoes, "ADMIN_EMAIL", "diretor@empresa.com")
    try:
        await servico_email.enviar_solicitacao_aprovacao(
            email_admin=email_destino,
            nome_solicitante=novo_usuario.nome,
            email_solicitante=novo_usuario.email,
            token_aprovacao=token,
        )
    except Exception:
        logging.getLogger(__name__).warning(
            "Cadastro pendente: entrega de e-mail indisponível."
        )

    return {"mensagem": "Cadastro realizado. Aguarde a aprovação do administrador."}


@router.get("/me")
def perfil_atual(usuario: Usuario = Depends(get_usuario_atual)):
    return {
        "nome": usuario.nome,
        "email": usuario.email,
        "perfil": usuario.perfil,
        "vendedor_id": usuario.vendedor_id,
    }


@router.get("/usuarios")
def listar_cadastros(
    db: Session = Depends(get_db), _: Usuario = Depends(obter_usuario_administrador)
):
    return [
        {
            "id": u.id,
            "nome": u.nome,
            "email": u.email,
            "aprovado": u.aprovado,
            "ativo": u.ativo,
            "perfil": u.perfil,
            "vendedor_id": u.vendedor_id,
        }
        for u in db.query(Usuario).order_by(Usuario.id).all()
    ]


@router.post("/usuarios/{usuario_id}/aprovar")
def aprovar_cadastro(
    usuario_id: int,
    db: Session = Depends(get_db),
    _: Usuario = Depends(obter_usuario_administrador),
):
    if not ServicoAutenticacao(db).aprovar_usuario(usuario_id):
        raise HTTPException(404, "Usuário não encontrado.")
    return {"mensagem": "Usuário aprovado."}


@router.put("/usuarios/{usuario_id}/acesso")
def definir_acesso(
    usuario_id: int,
    dados: AcessoUsuarioRequest,
    db: Session = Depends(get_db),
    admin: Usuario = Depends(obter_usuario_administrador),
):
    usuario = db.get(Usuario, usuario_id)
    if not usuario:
        raise HTTPException(404, "Usuário não encontrado.")
    if usuario.id == admin.id and dados.perfil != usuario.perfil:
        raise HTTPException(400, "Você não pode alterar o próprio perfil.")
    if dados.perfil == "vendedor":
        if dados.vendedor_id is None:
            raise HTTPException(422, "Informe o vendedor vinculado a este usuário.")
        if not db.get(Vendedor, dados.vendedor_id):
            raise HTTPException(404, "Vendedor não encontrado.")
    usuario.perfil = dados.perfil
    usuario.vendedor_id = dados.vendedor_id if dados.perfil == "vendedor" else None
    db.commit()
    return {
        "id": usuario.id,
        "perfil": usuario.perfil,
        "vendedor_id": usuario.vendedor_id,
    }


@router.get("/aprovar", response_class=HTMLResponse)
def aprovar_usuario_via_link(
    token: str = Query(..., description="Token de aprovação recebido por e-mail"),
    db: Session = Depends(get_db),
):
    try:
        usuario_id = validar_token_aprovacao(token, max_horas=48)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))

    servico = ServicoAutenticacao(db_session=db)
    sucesso = servico.aprovar_usuario(usuario_id)

    if not sucesso:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Usuário não encontrado para aprovação.",
        )

    return """
    <html>
        <body style="font-family: Arial, sans-serif; display: flex; justify-content: center; align-items: center; height: 80vh; background-color: #f8f9fa;">
            <div style="background: white; padding: 40px; border-radius: 8px; box-shadow: 0 4px 6px rgba(0,0,0,0.1); text-align: center; max-width: 420px;">
                <h2 style="color: #28a745;">Acesso Autorizado!</h2>
                <p style="color: #555;">O usuário foi aprovado e já pode efetuar login na plataforma.</p>
            </div>
        </body>
    </html>
    """

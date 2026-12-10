import hashlib
import hmac
import os
import re
import bcrypt
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

from cryptography.fernet import Fernet
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from jose import JWTError, jwt

from src.backend.app.core.config import configuracoes

CIFRADOR_FERNET = Fernet(configuracoes.SECRET_ENCRYPTION_KEY.encode("utf-8"))
SAL_INDICE_DOCUMENTO = configuracoes.BLIND_INDEX_SALT or configuracoes.SECRET_KEY


def gerar_hash_senha(senha: str) -> str:
    # O bcrypt considera até 72 bytes da senha.
    senha_bytes = senha.encode("utf-8")[:72]
    salt = bcrypt.gensalt()
    return bcrypt.hashpw(senha_bytes, salt).decode("utf-8")


def verificar_senha(senha_plana: str, senha_hash: str) -> bool:
    try:
        senha_bytes = senha_plana.encode("utf-8")[:72]
        hash_bytes = senha_hash.encode("utf-8")
        return bcrypt.checkpw(senha_bytes, hash_bytes)
    except Exception:
        return False


def encriptar_dado(dado: Optional[str]) -> Optional[str]:
    if not dado:
        return None
    return CIFRADOR_FERNET.encrypt(str(dado).encode("utf-8")).decode("utf-8")


def decriptar_dado(dado_cifrado: Optional[str]) -> Optional[str]:
    if not dado_cifrado:
        return None
    try:
        return CIFRADOR_FERNET.decrypt(dado_cifrado.encode("utf-8")).decode("utf-8")
    except Exception:
        return "[DADO CORROMPIDO]"


def gerar_indice_documento(documento: Optional[str]) -> Optional[str]:
    if not documento:
        return None
    doc_limpo = re.sub(r"\D", "", str(documento)).strip()
    if not doc_limpo:
        doc_limpo = str(documento).strip()
    if not doc_limpo:
        return None
    return hmac.new(
        SAL_INDICE_DOCUMENTO.encode("utf-8"),
        doc_limpo.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def criar_token_acesso(
    dados: Dict[str, Any], expira_em: Optional[timedelta] = None
) -> str:
    conteudo_token = dados.copy()
    agora = datetime.now(timezone.utc)
    duracao = expira_em or timedelta(minutes=configuracoes.ACCESS_TOKEN_EXPIRE_MINUTES)
    conteudo_token.update({"iat": agora, "exp": agora + duracao})
    return jwt.encode(
        conteudo_token,
        configuracoes.JWT_SECRET_KEY or configuracoes.SECRET_KEY,
        algorithm=configuracoes.JWT_ALGORITHM,
    )


def verificar_token_acesso(token: str) -> Optional[Dict[str, Any]]:
    try:
        return jwt.decode(
            token,
            configuracoes.JWT_SECRET_KEY or configuracoes.SECRET_KEY,
            algorithms=[configuracoes.JWT_ALGORITHM],
        )
    except JWTError:
        return None


def decodificar_token_acesso(token: str) -> Optional[Dict[str, Any]]:
    return verificar_token_acesso(token)


_SALT_APROVACAO = "aprovacao-usuario"


def _assinador_aprovacao() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(configuracoes.SECRET_KEY, salt=_SALT_APROVACAO)


def gerar_token_aprovacao(usuario_id: int) -> str:
    return _assinador_aprovacao().dumps({"usuario_id": usuario_id})


def validar_token_aprovacao(token: str, max_horas: int = 48) -> int:
    try:
        dados = _assinador_aprovacao().loads(token, max_age=max_horas * 3600)
    except SignatureExpired:
        raise ValueError("Link de aprovação expirado.")
    except BadSignature:
        raise ValueError("Link de aprovação inválido.")
    return int(dados["usuario_id"])

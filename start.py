"""Render: migrações verificadas, administrador inicial e API na porta PORT."""
import os
from pathlib import Path
import uvicorn
from alembic import command
from alembic.config import Config


def executar_migracoes():
    config = Config(str(Path(__file__).parent / "alembic.ini"))
    command.upgrade(config, "head")


def criar_administrador_inicial():
    from src.backend.app.core.config import configuracoes
    from src.backend.app.core.database import SessionLocal
    from src.backend.app.core.security import gerar_hash_senha
    from src.backend.app.models import Usuario
    if not configuracoes.ADMIN_PASSWORD:
        return
    if len(configuracoes.ADMIN_PASSWORD.encode()) < 8:
        raise ValueError("ADMIN_PASSWORD deve ter pelo menos 8 bytes.")
    with SessionLocal() as db:
        email = configuracoes.ADMIN_EMAIL.strip().lower()
        if not db.query(Usuario).filter_by(email=email).first():
            db.add(Usuario(nome=configuracoes.ADMIN_NAME, email=email,
                           senha_hash=gerar_hash_senha(configuracoes.ADMIN_PASSWORD),
                           perfil="admin", ativo=True, aprovado=True))
            db.commit()


if __name__ == "__main__":
    executar_migracoes()  # Falha interrompe o deploy; nunca marca revisões não executadas.
    criar_administrador_inicial()
    uvicorn.run("src.backend.main:app", host="0.0.0.0", port=int(os.environ.get("PORT", 8000)))

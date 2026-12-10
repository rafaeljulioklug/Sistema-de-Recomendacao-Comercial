from typing import Generator
import ssl
from sqlalchemy import create_engine
from sqlalchemy.engine import URL, make_url
from sqlalchemy.orm import declarative_base, sessionmaker, Session, with_loader_criteria
from sqlalchemy import event
from src.backend.app.core.config import configuracoes


def montar_url_banco():
    if configuracoes.DATABASE_URL:
        url = make_url(configuracoes.DATABASE_URL)
        if url.drivername in ("postgres", "postgresql"):
            url = url.set(drivername="postgresql+pg8000")
    else:
        url = URL.create(
            "postgresql+pg8000",
            username=configuracoes.DB_USER,
            password=configuracoes.DB_PASSWORD,
            host=configuracoes.DB_HOST,
            port=int(configuracoes.DB_PORT),
            database=configuracoes.DB_NAME,
        )
    if url.drivername == "postgresql+pg8000":
        # O pg8000 recebe a configuração de TLS fora da URL.
        url = url.set(
            query={
                k: v
                for k, v in url.query.items()
                if k not in ("sslmode", "channel_binding", "connect_timeout")
            }
        )
    return url


URL_BANCO = montar_url_banco()
opcoes = {"pool_pre_ping": True, "pool_recycle": 300}
if URL_BANCO.drivername.startswith("postgresql"):
    opcoes.update(
        pool_size=configuracoes.DATABASE_POOL_SIZE,
        max_overflow=configuracoes.DATABASE_MAX_OVERFLOW,
        pool_timeout=30,
    )
    if URL_BANCO.drivername == "postgresql+pg8000":
        parametros_originais = (
            make_url(configuracoes.DATABASE_URL).query
            if configuracoes.DATABASE_URL
            else {}
        )
        remoto = URL_BANCO.host not in (None, "localhost", "127.0.0.1", "::1")
        usar_tls = remoto or parametros_originais.get("sslmode") in (
            "require",
            "verify-ca",
            "verify-full",
        )
        opcoes["connect_args"] = {
            "timeout": int(parametros_originais.get("connect_timeout", 20))
        }
        if usar_tls:
            opcoes["connect_args"]["ssl_context"] = ssl.create_default_context()
elif URL_BANCO.drivername == "sqlite":
    opcoes["connect_args"] = {"check_same_thread": False}
motor_banco = create_engine(URL_BANCO, **opcoes)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=motor_banco)
Base = declarative_base()


@event.listens_for(Session, "do_orm_execute")
def filtrar_vendas_comerciais(consulta):
    """Aplica a elegibilidade às leituras ORM. As consultas administrativas podem incluir vendas excluídas explicitamente."""
    if consulta.is_select and not consulta.execution_options.get(
        "incluir_vendas_excluidas", False
    ):
        from src.backend.app.models.venda import Venda

        consulta.statement = consulta.statement.options(
            with_loader_criteria(
                Venda,
                lambda venda: venda.considerar_analises.is_(True),
                include_aliases=True,
            )
        )
        if not consulta.execution_options.get("incluir_ajustes_comissionados", False):
            consulta.statement = consulta.statement.options(
                with_loader_criteria(
                    Venda,
                    lambda venda: venda.nova_compra.is_(True),
                    include_aliases=True,
                )
            )


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

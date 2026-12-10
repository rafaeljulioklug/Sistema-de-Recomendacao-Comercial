from fastapi_mail import ConnectionConfig, FastMail, MessageSchema, MessageType
from pydantic import EmailStr
from html import escape

from src.backend.app.core.config import configuracoes


class ServicoEmail:

    def __init__(self):
        self.cliente_email = None
        if not configuracoes.MAIL_ENABLED:
            return
        self.configuracao_email = ConnectionConfig(
            MAIL_USERNAME=configuracoes.MAIL_USERNAME,
            MAIL_PASSWORD=configuracoes.MAIL_PASSWORD,
            MAIL_FROM=configuracoes.MAIL_FROM,
            MAIL_PORT=configuracoes.MAIL_PORT,
            MAIL_SERVER=configuracoes.MAIL_SERVER,
            MAIL_STARTTLS=configuracoes.MAIL_STARTTLS,
            MAIL_SSL_TLS=configuracoes.MAIL_SSL_TLS,
            USE_CREDENTIALS=True,
        )
        self.cliente_email = FastMail(self.configuracao_email)

    async def enviar_solicitacao_aprovacao(
        self,
        email_admin: EmailStr,
        nome_solicitante: str,
        email_solicitante: str,
        token_aprovacao: str,
        base_url: str = None,
    ):
        if self.cliente_email is None:
            return False
        nome_solicitante = escape(nome_solicitante)
        email_solicitante = escape(email_solicitante)
        origem = base_url or getattr(
            configuracoes, "BACKEND_URL", "http://localhost:8000"
        )
        link_aprovacao = f"{origem}/api/v1/auth/aprovar?token={token_aprovacao}"

        corpo_html = f"""
        <html>
            <body style="font-family: Arial, sans-serif; color: #333; line-height: 1.6;">
                <h2 style="color: #0056b3;">Novo Cadastro Aguardando Aprovação</h2>
                <p>Um novo colaborador solicitou acesso ao <strong>Sistema de Inteligência Comercial</strong>:</p>
                <ul>
                    <li><strong>Nome:</strong> {nome_solicitante}</li>
                    <li><strong>E-mail:</strong> {email_solicitante}</li>
                </ul>
                <p>Para autorizar o acesso à carteira de clientes e métricas, clique no botão abaixo:</p>
                <p style="margin: 25px 0;">
                    <a href="{link_aprovacao}" 
                       style="background-color: #28a745; color: white; padding: 12px 24px; text-decoration: none; border-radius: 5px; font-weight: bold; display: inline-block;">
                        Aprovar Acesso de {nome_solicitante}
                    </a>
                </p>
                <p style="font-size: 12px; color: #888;">
                    Este link é válido por tempo limitado.<br>
                    Se o botão não funcionar, acesse diretamente:<br>
                    {link_aprovacao}
                </p>
            </body>
        </html>
        """

        mensagem = MessageSchema(
            subject=f"[Aprovação Necessária] Novo usuário: {nome_solicitante}",
            recipients=[email_admin],
            body=corpo_html,
            subtype=MessageType.html,
        )

        await self.cliente_email.send_message(mensagem)
        return True

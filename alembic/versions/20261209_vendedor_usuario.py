"""Vincula o usuário de perfil vendedor a um vendedor do cadastro."""
from alembic import op
import sqlalchemy as sa

revision = '20261209_vendedor_usuario'
down_revision = '20261109_resultados_acoes'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('usuarios') as tabela:
        tabela.add_column(sa.Column('vendedor_id', sa.Integer(), nullable=True))
        tabela.create_foreign_key('fk_usuarios_vendedor_id', 'vendedores', ['vendedor_id'], ['id'], ondelete='SET NULL')


def downgrade():
    with op.batch_alter_table('usuarios') as tabela:
        tabela.drop_constraint('fk_usuarios_vendedor_id', type_='foreignkey')
        tabela.drop_column('vendedor_id')

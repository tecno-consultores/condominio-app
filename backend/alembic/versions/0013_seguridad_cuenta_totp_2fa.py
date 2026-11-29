"""Seguridad de cuenta y autenticación 2FA TOTP cifrada AES-256-GCM en usuarios (Hito 30)

Revision ID: 0013_seguridad_cuenta_totp_2fa
Revises: 0012_configuracion_mapa_y_2fa
Create Date: 2026-11-29

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0013_seguridad_cuenta_totp_2fa"
down_revision: str | None = "0012_configuracion_mapa_y_2fa"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("usuarios") as batch_op:
        batch_op.add_column(sa.Column("totp_enabled", sa.Boolean(), server_default=sa.false(), nullable=False))
        batch_op.add_column(sa.Column("totp_secret_ciphertext", sa.LargeBinary(), nullable=True))
        batch_op.add_column(sa.Column("totp_secret_iv", sa.LargeBinary(), nullable=True))
        batch_op.add_column(sa.Column("totp_secret_tag", sa.LargeBinary(), nullable=True))
        batch_op.add_column(sa.Column("totp_recovery_codes_hashes", sa.Text(), server_default="[]", nullable=False))


def downgrade() -> None:
    with op.batch_alter_table("usuarios") as batch_op:
        batch_op.drop_column("totp_recovery_codes_hashes")
        batch_op.drop_column("totp_secret_tag")
        batch_op.drop_column("totp_secret_iv")
        batch_op.drop_column("totp_secret_ciphertext")
        batch_op.drop_column("totp_enabled")

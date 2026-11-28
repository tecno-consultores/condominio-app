"""Funcionalidad PropTech complementaria: recuperación, multi-inmueble, estacionamientos y maleteros (Hito 24)

Revision ID: 0011_proptech_complementaria
Revises: 0010_rls_multitenant_worm_checks
Create Date: 2026-11-24

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0011_proptech_complementaria"
down_revision: str | None = "0010_rls_multitenant_worm_checks"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NEW_TENANT_TABLES: tuple[str, ...] = ("puestos_estacionamiento", "maleteros")

_POLICY_EXPR = (
    "COALESCE(current_setting('app.is_superadmin', true), 'false') = 'true' "
    "OR condominio_id = NULLIF(current_setting('app.current_tenant_id', true), '')::integer"
)


def upgrade() -> None:
    is_pg = op.get_bind().dialect.name == "postgresql"

    with op.batch_alter_table("usuarios") as batch_op:
        batch_op.add_column(sa.Column("debe_cambiar_password", sa.Boolean(), server_default=sa.false(), nullable=False))
        batch_op.add_column(sa.Column("unidad_activa_id", sa.Integer(), nullable=True))
        batch_op.create_foreign_key(
            "fk_usuarios_unidad_activa_id",
            "unidades",
            ["unidad_activa_id"],
            ["id"],
            ondelete="SET NULL",
        )
    op.create_index(op.f("ix_usuarios_unidad_activa_id"), "usuarios", ["unidad_activa_id"], unique=False)

    op.create_table(
        "puestos_estacionamiento",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("condominio_id", sa.Integer(), server_default="1", nullable=False),
        sa.Column("unidad_id", sa.Integer(), nullable=True),
        sa.Column("codigo", sa.String(length=40), nullable=False),
        sa.Column("ubicacion", sa.String(length=120), nullable=False),
        sa.Column("tipo", sa.String(length=30), server_default="TECHADO", nullable=False),
        sa.Column("alicuota_adicional", sa.Numeric(precision=7, scale=4), server_default="0.0000", nullable=False),
        sa.Column("tarifa_fija_usd", sa.Numeric(precision=12, scale=2), nullable=True),
        sa.Column("activo", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(
            ["unidad_id"],
            ["unidades.id"],
            name="fk_puestos_estacionamiento_unidad_id",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_puestos_estacionamiento"),
        sa.UniqueConstraint("condominio_id", "codigo", name="uq_puesto_estacionamiento_condominio_codigo"),
        sa.CheckConstraint(
            "alicuota_adicional >= 0 AND alicuota_adicional <= 100",
            name="ck_puestos_alicuota_rango",
        ),
        sa.CheckConstraint(
            "tarifa_fija_usd IS NULL OR tarifa_fija_usd >= 0",
            name="ck_puestos_tarifa_no_neg",
        ),
    )
    op.create_index(
        op.f("ix_puestos_estacionamiento_condominio_id"),
        "puestos_estacionamiento",
        ["condominio_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_puestos_estacionamiento_unidad_id"),
        "puestos_estacionamiento",
        ["unidad_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_puestos_estacionamiento_codigo"),
        "puestos_estacionamiento",
        ["codigo"],
        unique=False,
    )

    op.create_table(
        "maleteros",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("condominio_id", sa.Integer(), server_default="1", nullable=False),
        sa.Column("unidad_id", sa.Integer(), nullable=True),
        sa.Column("codigo", sa.String(length=40), nullable=False),
        sa.Column("ubicacion", sa.String(length=120), nullable=False),
        sa.Column("alicuota_adicional", sa.Numeric(precision=7, scale=4), server_default="0.0000", nullable=False),
        sa.Column("tarifa_fija_usd", sa.Numeric(precision=12, scale=2), nullable=True),
        sa.Column("activo", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(
            ["unidad_id"],
            ["unidades.id"],
            name="fk_maleteros_unidad_id",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_maleteros"),
        sa.UniqueConstraint("condominio_id", "codigo", name="uq_maletero_condominio_codigo"),
        sa.CheckConstraint(
            "alicuota_adicional >= 0 AND alicuota_adicional <= 100",
            name="ck_maleteros_alicuota_rango",
        ),
        sa.CheckConstraint(
            "tarifa_fija_usd IS NULL OR tarifa_fija_usd >= 0",
            name="ck_maleteros_tarifa_no_neg",
        ),
    )
    op.create_index(op.f("ix_maleteros_condominio_id"), "maleteros", ["condominio_id"], unique=False)
    op.create_index(op.f("ix_maleteros_unidad_id"), "maleteros", ["unidad_id"], unique=False)
    op.create_index(op.f("ix_maleteros_codigo"), "maleteros", ["codigo"], unique=False)

    if is_pg:
        for table_name in NEW_TENANT_TABLES:
            op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {table_name} TO condominio_app_runtime")
            op.execute(f"GRANT USAGE, SELECT ON SEQUENCE {table_name}_id_seq TO condominio_app_runtime")
            op.execute(f"ALTER TABLE {table_name} ENABLE ROW LEVEL SECURITY")
            op.execute(f"ALTER TABLE {table_name} FORCE ROW LEVEL SECURITY")
            op.execute(
                f"CREATE POLICY tenant_isolation_policy ON {table_name} AS PERMISSIVE FOR ALL "
                f"USING ({_POLICY_EXPR}) WITH CHECK ({_POLICY_EXPR})"
            )


def downgrade() -> None:
    is_pg = op.get_bind().dialect.name == "postgresql"

    if is_pg:
        for table_name in reversed(NEW_TENANT_TABLES):
            op.execute(f"DROP POLICY IF EXISTS tenant_isolation_policy ON {table_name}")
            op.execute(f"ALTER TABLE {table_name} NO FORCE ROW LEVEL SECURITY")
            op.execute(f"ALTER TABLE {table_name} DISABLE ROW LEVEL SECURITY")
            op.execute(f"REVOKE ALL PRIVILEGES ON SEQUENCE {table_name}_id_seq FROM condominio_app_runtime")
            op.execute(f"REVOKE ALL PRIVILEGES ON TABLE {table_name} FROM condominio_app_runtime")

    op.drop_index(op.f("ix_maleteros_codigo"), table_name="maleteros")
    op.drop_index(op.f("ix_maleteros_unidad_id"), table_name="maleteros")
    op.drop_index(op.f("ix_maleteros_condominio_id"), table_name="maleteros")
    op.drop_table("maleteros")

    op.drop_index(op.f("ix_puestos_estacionamiento_codigo"), table_name="puestos_estacionamiento")
    op.drop_index(op.f("ix_puestos_estacionamiento_unidad_id"), table_name="puestos_estacionamiento")
    op.drop_index(op.f("ix_puestos_estacionamiento_condominio_id"), table_name="puestos_estacionamiento")
    op.drop_table("puestos_estacionamiento")

    op.drop_index(op.f("ix_usuarios_unidad_activa_id"), table_name="usuarios")
    with op.batch_alter_table("usuarios") as batch_op:
        batch_op.drop_constraint("fk_usuarios_unidad_activa_id", type_="foreignkey")
        batch_op.drop_column("unidad_activa_id")
        batch_op.drop_column("debe_cambiar_password")

"""Configuración de condominio (feature flags, timeout, 2FA) y coordenadas de estructura (Hito 28)

Revision ID: 0012_configuracion_mapa_y_2fa
Revises: 0011_proptech_complementaria
Create Date: 2026-11-28

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0012_configuracion_mapa_y_2fa"
down_revision: str | None = "0011_proptech_complementaria"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_DEFAULT_FUNCIONES_JSON = (
    '{"areas_sociales":true,"bitacora_actas":true,"cartas_consulta":true,'
    '"complementos_estacionamiento_maletero":true,"galeria_voceros":true,'
    '"incidencias":true,"paqueteria_garita":true,"pases_visita_qr":true,'
    '"tareas_conserjeria":true}'
)

_POLICY_EXPR = (
    "COALESCE(current_setting('app.is_superadmin', true), 'false') = 'true' "
    "OR condominio_id = NULLIF(current_setting('app.current_tenant_id', true), '')::integer"
)


def upgrade() -> None:
    is_pg = op.get_bind().dialect.name == "postgresql"

    op.create_table(
        "configuracion_condominio",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("condominio_id", sa.Integer(), server_default="1", nullable=False),
        sa.Column("funciones_activas_json", sa.Text(), server_default=_DEFAULT_FUNCIONES_JSON, nullable=False),
        sa.Column("timeout_inactividad_admin_min", sa.Integer(), server_default="15", nullable=False),
        sa.Column("timeout_inactividad_residente_min", sa.Integer(), server_default="30", nullable=False),
        sa.Column("exigir_2fa_privilegiados", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("actualizado_en", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_configuracion_condominio"),
        sa.UniqueConstraint("condominio_id", name="uq_configuracion_condominio_condominio_id"),
        sa.CheckConstraint(
            "timeout_inactividad_admin_min >= 5 AND timeout_inactividad_admin_min <= 120",
            name="ck_config_timeout_admin_rango",
        ),
        sa.CheckConstraint(
            "timeout_inactividad_residente_min >= 5 AND timeout_inactividad_residente_min <= 120",
            name="ck_config_timeout_residente_rango",
        ),
    )
    op.create_index(
        op.f("ix_configuracion_condominio_condominio_id"),
        "configuracion_condominio",
        ["condominio_id"],
        unique=False,
    )

    with op.batch_alter_table("estructuras") as batch_op:
        batch_op.add_column(sa.Column("latitud", sa.Numeric(precision=9, scale=6), nullable=True))
        batch_op.add_column(sa.Column("longitud", sa.Numeric(precision=9, scale=6), nullable=True))
        batch_op.create_check_constraint(
            "ck_estructuras_latitud_rango",
            "latitud IS NULL OR (latitud >= -90 AND latitud <= 90)",
        )
        batch_op.create_check_constraint(
            "ck_estructuras_longitud_rango",
            "longitud IS NULL OR (longitud >= -180 AND longitud <= 180)",
        )
        batch_op.create_check_constraint(
            "ck_estructuras_coords_pareja",
            "(latitud IS NULL AND longitud IS NULL) OR (latitud IS NOT NULL AND longitud IS NOT NULL)",
        )

    if is_pg:
        op.execute("SET LOCAL app.is_superadmin = 'true'")
        op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON configuracion_condominio TO condominio_app_runtime")
        op.execute("GRANT USAGE, SELECT ON SEQUENCE configuracion_condominio_id_seq TO condominio_app_runtime")
        op.execute("ALTER TABLE configuracion_condominio ENABLE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE configuracion_condominio FORCE ROW LEVEL SECURITY")
        op.execute(
            "CREATE POLICY tenant_isolation_policy ON configuracion_condominio AS PERMISSIVE FOR ALL "
            f"USING ({_POLICY_EXPR}) WITH CHECK ({_POLICY_EXPR})"
        )

    op.execute("UPDATE estructuras SET tipo = 'TORRE' WHERE tipo = 'EDIFICIO'")


def downgrade() -> None:
    is_pg = op.get_bind().dialect.name == "postgresql"

    if is_pg:
        op.execute("DROP POLICY IF EXISTS tenant_isolation_policy ON configuracion_condominio")
        op.execute("ALTER TABLE configuracion_condominio NO FORCE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE configuracion_condominio DISABLE ROW LEVEL SECURITY")
        op.execute("REVOKE ALL PRIVILEGES ON SEQUENCE configuracion_condominio_id_seq FROM condominio_app_runtime")
        op.execute("REVOKE ALL PRIVILEGES ON TABLE configuracion_condominio FROM condominio_app_runtime")

    with op.batch_alter_table("estructuras") as batch_op:
        batch_op.drop_constraint("ck_estructuras_coords_pareja", type_="check")
        batch_op.drop_constraint("ck_estructuras_longitud_rango", type_="check")
        batch_op.drop_constraint("ck_estructuras_latitud_rango", type_="check")
        batch_op.drop_column("longitud")
        batch_op.drop_column("latitud")

    op.drop_index(op.f("ix_configuracion_condominio_condominio_id"), table_name="configuracion_condominio")
    op.drop_table("configuracion_condominio")

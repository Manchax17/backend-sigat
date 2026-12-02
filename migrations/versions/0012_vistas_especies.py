"""Publica vistas del desglose y del MTD por especie. Revisión: 0012."""

from pathlib import Path

from alembic import op
from sqlalchemy.util import await_only

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None

ARCHIVO = Path(__file__).resolve().parents[2] / "bd" / "sql" / "21_vistas_especies.sql"


def upgrade() -> None:
    crudo = op.get_bind().connection.driver_connection
    await_only(crudo.execute(ARCHIVO.read_text(encoding="utf-8")))  # type: ignore[union-attr]


def downgrade() -> None:
    op.execute("DROP VIEW sigat.v_mtd_serie_lote_especie")
    op.execute("DROP VIEW sigat.v_desglose_lectura_especie")

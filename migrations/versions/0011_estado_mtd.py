"""Oculta índices y conceptos de periodos sin exposición válida. Revisión: 0011."""

from pathlib import Path

from alembic import op
from sqlalchemy.util import await_only

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None

ARCHIVO = Path(__file__).resolve().parents[2] / "bd" / "sql" / "20_estado_mtd.sql"


def upgrade() -> None:
    crudo = op.get_bind().connection.driver_connection
    await_only(crudo.execute(ARCHIVO.read_text(encoding="utf-8")))  # type: ignore[union-attr]


def downgrade() -> None:
    op.execute("""CREATE OR REPLACE VIEW sigat.v_mtd_vigente AS
        SELECT DISTINCT ON (peri_id, COALESCE(espm_id, 0)) * FROM sigat.indice_mtd
        ORDER BY peri_id, COALESCE(espm_id, 0), indi_version DESC""")
    op.execute("""CREATE OR REPLACE VIEW sigat.v_concepto_vigente AS
        SELECT DISTINCT ON (lote_id, peri_id) * FROM sigat.concepto_aptitud
        ORDER BY lote_id, peri_id, conc_version DESC""")
    op.execute("DROP TABLE sigat.periodo_mtd_estado")

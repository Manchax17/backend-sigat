"""Agrega el desglose opcional por especie de cada versión de lectura.

Revisión: 0010
"""

from pathlib import Path

from alembic import op
from sqlalchemy.util import await_only

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None

ARCHIVO = Path(__file__).resolve().parents[2] / "bd" / "sql" / "19_sprint4_lectura_especie.sql"


def upgrade() -> None:
    crudo = op.get_bind().connection.driver_connection
    await_only(crudo.execute(ARCHIVO.read_text(encoding="utf-8")))  # type: ignore[union-attr]


def downgrade() -> None:
    # Rechaza la reversión si se perderían desgloses ya registrados.
    op.execute("""
        DO $$ BEGIN
          IF EXISTS (SELECT 1 FROM sigat.lectura_trampa_especie) THEN
            RAISE EXCEPTION 'No se puede revertir 0010: existen desgloses por especie';
          END IF;
        END $$
    """)
    op.execute("DROP TABLE sigat.lectura_trampa_especie")

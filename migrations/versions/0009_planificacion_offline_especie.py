"""Planificación offline por lote: ``plal_trabajo_en``, visita en ``no_ejecutada`` y comentario RF-012.

Qué hace: ejecuta ``bd/sql/18_sprint4_especie_planificacion.sql``, que SOLO AGREGA la columna
``planificacion_lote.plal_trabajo_en`` (cuándo se hizo el trabajo; ``plal_resuelta_en`` sigue
siendo la confirmación del servidor), ELIMINA la restricción
``planificacion_lote_visita_solo_ejecutada`` (la visita también respalda un «no se ejecutó»;
la justificación obligatoria se mantiene), reemplaza el disparador
``sigat.fn_planificacion_lote_resultado`` por una versión que admite la columna nueva y corrige
el comentario de ``lectura_trampa.lect_coincide_lote`` (desde RF-012 lo calcula el servidor).

Por qué en un archivo nuevo y no en ``08_ajustes_v8.sql`` / ``01_esquema_completo.sql``: esas
revisones ya corrieron en las bases existentes; editarlas cambiaría retroactivamente lo que
hicieron. Mismo patrón que 0003 a 0008.

``downgrade`` elimina la columna, restaura la restricción, el disparador y el comentario tal
como los dejaron las revisiones 0008/0001. No toca ninguna otra columna, tabla ni vista.

Revisión: 0009
"""

from pathlib import Path

from alembic import op
from sqlalchemy.util import await_only

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None

ARCHIVO = Path(__file__).resolve().parents[2] / "bd" / "sql" / "18_sprint4_especie_planificacion.sql"

# Cuerpo del disparador tal como lo dejó la revisión 0008 (bd/sql/08_ajustes_v8.sql),
# sin plal_trabajo_en: la columna nueva no existía todavía.
DISPARADOR_ANTERIOR = """
CREATE OR REPLACE FUNCTION sigat.fn_planificacion_lote_resultado() RETURNS trigger LANGUAGE plpgsql SET search_path = sigat, public AS $$
DECLARE v_estado text; v_dest integer; v_rol text; v_vis_usua integer; v_actor integer := fn_usuario_actual(); v_oper operacion_sync%ROWTYPE;
BEGIN
  IF (to_jsonb(NEW) - ARRAY['plal_estado','plal_observacion','plal_resuelta_en','visi_id','plal_oper_id'])
     <> (to_jsonb(OLD) - ARRAY['plal_estado','plal_observacion','plal_resuelta_en','visi_id','plal_oper_id']) THEN
    RAISE EXCEPTION 'Solo cambia el resultado del lote; la planificación y el lote no se modifican' USING ERRCODE = 'integrity_constraint_violation';
  END IF;
  IF (NEW.plal_estado, NEW.plal_observacion, NEW.plal_resuelta_en, NEW.visi_id)
     IS NOT DISTINCT FROM (OLD.plal_estado, OLD.plal_observacion, OLD.plal_resuelta_en, OLD.visi_id) THEN
    RETURN NEW;
  END IF;
  SELECT p.plan_estado, p.usua_id_destinatario, r.rol_codigo INTO v_estado, v_dest, v_rol
    FROM planificacion p JOIN usuario u ON u.usua_id = p.usua_id_destinatario JOIN rol r ON r.rol_id = u.rol_id WHERE p.plan_id = NEW.plan_id;
  IF v_rol <> 'TECNICO' THEN
    RAISE EXCEPTION 'Solo las actividades asignadas a un técnico registran resultado por lote' USING ERRCODE = 'integrity_constraint_violation';
  END IF;
  IF v_estado <> 'pendiente' THEN
    RAISE EXCEPTION 'La actividad ya está completada: sus resultados no se modifican' USING ERRCODE = 'integrity_constraint_violation';
  END IF;
  IF v_actor IS DISTINCT FROM v_dest THEN
    RAISE EXCEPTION 'Solo el técnico asignado registra el resultado de la actividad' USING ERRCODE = 'integrity_constraint_violation';
  END IF;
  IF OLD.plal_estado = 'pendiente' THEN
    IF NEW.plal_estado <> 'pendiente' THEN NEW.plal_resuelta_en := COALESCE(NEW.plal_resuelta_en, now()); END IF;
  ELSIF (NEW.plal_estado, NEW.plal_observacion, NEW.plal_resuelta_en) IS DISTINCT FROM (OLD.plal_estado, OLD.plal_observacion, OLD.plal_resuelta_en)
        OR OLD.visi_id IS NOT NULL THEN
    RAISE EXCEPTION 'El resultado ya registrado no se modifica (solo puede enlazarse la visita que lo respalda)' USING ERRCODE = 'integrity_constraint_violation';
  END IF;
  IF OLD.plal_oper_id IS NOT NULL AND NEW.plal_oper_id IS DISTINCT FROM OLD.plal_oper_id THEN
    RAISE EXCEPTION 'La operación de sincronización del resultado es inmutable' USING ERRCODE = 'integrity_constraint_violation';
  END IF;
  IF NEW.plal_oper_id IS NOT NULL AND NEW.plal_oper_id IS DISTINCT FROM OLD.plal_oper_id THEN
    IF OLD.plal_estado <> 'pendiente' OR NEW.plal_estado = 'pendiente' THEN
      RAISE EXCEPTION 'La operación offline se vincula solo al registrar inicialmente el resultado' USING ERRCODE = 'integrity_constraint_violation';
    END IF;
    SELECT * INTO v_oper FROM operacion_sync WHERE oper_id = NEW.plal_oper_id;
    IF NOT FOUND OR v_oper.oper_entidad IS DISTINCT FROM 'planificacion_lote'
       OR v_oper.oper_registro_id IS DISTINCT FROM NEW.plal_sync_id
       OR v_oper.usua_id IS DISTINCT FROM v_dest THEN
      RAISE EXCEPTION 'Operación offline no coincide con la actividad, el usuario o la entidad' USING ERRCODE = 'integrity_constraint_violation';
    END IF;
  END IF;
  IF NEW.visi_id IS NOT NULL AND NEW.visi_id IS DISTINCT FROM OLD.visi_id THEN
    SELECT usua_id INTO v_vis_usua FROM visita WHERE visi_id = NEW.visi_id;
    IF v_vis_usua IS DISTINCT FROM v_dest THEN
      RAISE EXCEPTION 'La visita que respalda el resultado debe ser del técnico asignado' USING ERRCODE = 'integrity_constraint_violation';
    END IF;
  END IF;
  RETURN NEW;
END $$;
"""

# Texto histórico del comentario, tal como lo dejó bd/sql/01_esquema_completo.sql.
COMENTARIO_ANTERIOR = (
    "Resultado de la comparación trampa–lote–ubicación hecha por el dispositivo (RF-012). "
    "Falso = hubo advertencia y el usuario confirmó; no bloquea."
)


def upgrade() -> None:
    crudo = op.get_bind().connection.driver_connection
    await_only(crudo.execute(ARCHIVO.read_text(encoding="utf-8")))  # type: ignore[union-attr]


def downgrade() -> None:
    crudo = op.get_bind().connection.driver_connection
    await_only(crudo.execute(DISPARADOR_ANTERIOR))  # type: ignore[union-attr]
    await_only(
        crudo.execute(f"COMMENT ON COLUMN sigat.lectura_trampa.lect_coincide_lote IS '{COMENTARIO_ANTERIOR}'")
    )  # type: ignore[union-attr]
    op.execute("ALTER TABLE sigat.planificacion_lote DROP COLUMN plal_trabajo_en")
    # Último paso: falla si quedó algún resultado con visita en no_ejecutada, que es
    # precisamente el dato que este rollback ya no admite (avise antes de revertir).
    op.execute(
        "ALTER TABLE sigat.planificacion_lote "
        "ADD CONSTRAINT planificacion_lote_visita_solo_ejecutada "
        "CHECK (visi_id IS NULL OR plal_estado = 'ejecutada')"
    )

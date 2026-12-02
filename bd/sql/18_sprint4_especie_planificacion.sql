-- =====================================================================
-- SIGAT SPRINT 4 - Planificación offline por lote y lectura por especie
-- (revisión Alembic 0009)
-- Necesita: 01 a 17. Se puede volver a ejecutar donde lo indique cada bloque.
--
-- BLOQUE A. Planificación offline por lote (S4.3)
--   * planificacion_lote.plal_trabajo_en: cuándo SE HIZO el trabajo (reloj del
--     dispositivo en el sync, hora del servidor en línea). plal_resuelta_en sigue
--     siendo el momento en que el servidor CONFIRMA el resultado.
--   * Se elimina la restricción que exigía «visita solo en ejecutada»: la visita
--     también respalda un «no se ejecutó» (decisión S4; la justificación sigue
--     obligatoria y lo garantiza planificacion_lote_justifica_no_ejecutada).
--   * fn_planificacion_lote_resultado admite la columna nueva y la fija al resolver.
--   * lectura_trampa.lect_coincide_lote: el comentario decía que la comparación la
--     hacía el dispositivo; desde RF-012 la calcula el SERVIDOR (el valor del
--     dispositivo se ignora). Solo se corrige el comentario.
--
-- BLOQUE B. Especie de la mosca y MTD por especie (S4.1)
--
-- Las vistas NO son un mecanismo de autorización: devuelven todas las filas. El
-- backend debe leer SIEMPRE con el filtro del usuario del token (RNF-015).
-- =====================================================================

-- ---------------------------------------------------------------------------------------
-- BLOQUE A1. Cuándo se hizo el trabajo
-- ---------------------------------------------------------------------------------------
ALTER TABLE sigat.planificacion_lote ADD COLUMN IF NOT EXISTS plal_trabajo_en timestamptz;
COMMENT ON COLUMN sigat.planificacion_lote.plal_trabajo_en IS
  'Momento en que se hizo el trabajo según el reloj del dispositivo (offline) o del servidor (en línea). plal_resuelta_en sigue siendo la confirmación del servidor. Nulo mientras el lote está pendiente.';

-- ---------------------------------------------------------------------------------------
-- BLOQUE A2. La visita ya no exige estado «ejecutada»
-- Se elimina SOLO la restricción; la justificación obligatoria de «no_ejecutada» se mantiene.
-- ---------------------------------------------------------------------------------------
DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM pg_constraint
              WHERE conname = 'planificacion_lote_visita_solo_ejecutada'
                AND conrelid = 'sigat.planificacion_lote'::regclass) THEN
    ALTER TABLE sigat.planificacion_lote DROP CONSTRAINT planificacion_lote_visita_solo_ejecutada;
  END IF;
END $$;

-- ---------------------------------------------------------------------------------------
-- BLOQUE A3. Disparador: admite plal_trabajo_en y lo fija al resolver
-- (cuerpo de 08_ajustes_v8.sql con la columna nueva en las dos listas de inmutabilidad
--  y en la guarda de «ya registrado»; además la guarda de fechas solo avisa, no bloquea)
-- ---------------------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION sigat.fn_planificacion_lote_resultado() RETURNS trigger LANGUAGE plpgsql SET search_path = sigat, public AS $$
DECLARE v_estado text; v_dest integer; v_rol text; v_vis_usua integer; v_actor integer := fn_usuario_actual(); v_oper operacion_sync%ROWTYPE;
BEGIN
  IF (to_jsonb(NEW) - ARRAY['plal_estado','plal_observacion','plal_resuelta_en','plal_trabajo_en','visi_id','plal_oper_id'])
     <> (to_jsonb(OLD) - ARRAY['plal_estado','plal_observacion','plal_resuelta_en','plal_trabajo_en','visi_id','plal_oper_id']) THEN
    RAISE EXCEPTION 'Solo cambia el resultado del lote; la planificación y el lote no se modifican' USING ERRCODE = 'integrity_constraint_violation';
  END IF;
  IF (NEW.plal_estado, NEW.plal_observacion, NEW.plal_resuelta_en, NEW.plal_trabajo_en, NEW.visi_id)
     IS NOT DISTINCT FROM (OLD.plal_estado, OLD.plal_observacion, OLD.plal_resuelta_en, OLD.plal_trabajo_en, OLD.visi_id) THEN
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
    IF NEW.plal_estado <> 'pendiente' THEN
      NEW.plal_resuelta_en := COALESCE(NEW.plal_resuelta_en, now());
      -- Si nadie informó cuándo se hizo el trabajo, se toma el momento de la confirmación.
      NEW.plal_trabajo_en := COALESCE(NEW.plal_trabajo_en, NEW.plal_resuelta_en);
    END IF;
  ELSIF (NEW.plal_estado, NEW.plal_observacion, NEW.plal_resuelta_en, NEW.plal_trabajo_en)
        IS DISTINCT FROM (OLD.plal_estado, OLD.plal_observacion, OLD.plal_resuelta_en, OLD.plal_trabajo_en)
        OR OLD.visi_id IS NOT NULL THEN
    RAISE EXCEPTION 'El resultado ya registrado no se modifica (solo puede enlazarse la visita que lo respalda)' USING ERRCODE = 'integrity_constraint_violation';
  END IF;
  -- El enlace a una operación offline no puede sustituirse ni añadirse después de registrar el resultado.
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
COMMENT ON FUNCTION sigat.fn_planificacion_lote_resultado() IS
  'SIGAT Sprint 4: registro de resultado por técnico, con plal_trabajo_en (cuándo se hizo el trabajo), visita admitida también en no_ejecutada y validación del enlace opcional a operacion_sync de la misma actividad y usuario.';

-- ---------------------------------------------------------------------------------------
-- BLOQUE A4. Comentario de lect_coincide_lote (RF-012: lo calcula el servidor)
-- En 01_esquema_completo.sql sigue el texto histórico «hecha por el dispositivo»;
-- se corrige aquí para no reescribir el paquete base.
-- ---------------------------------------------------------------------------------------
COMMENT ON COLUMN sigat.lectura_trampa.lect_coincide_lote IS
  'Resultado de la comparación trampa–lote–ubicación que calcula el SERVIDOR al aplicar la lectura (RF-012); el valor que traiga el dispositivo se ignora. Falso = la trampa no pertenece a los lotes de la visita: advertencia, no bloquea.';

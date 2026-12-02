-- Disponibilidad actual del recálculo sin alterar las restricciones de indice_mtd.
CREATE TABLE sigat.periodo_mtd_estado (
    peri_id bigint PRIMARY KEY REFERENCES sigat.periodo_trampeo (peri_id),
    peri_disponible boolean NOT NULL,
    peri_actualizado_en timestamptz NOT NULL DEFAULT now()
);

CREATE OR REPLACE VIEW sigat.v_mtd_vigente AS
SELECT DISTINCT ON (i.peri_id, COALESCE(i.espm_id, 0)) i.*
  FROM sigat.indice_mtd i
  LEFT JOIN sigat.periodo_mtd_estado e ON e.peri_id = i.peri_id
 WHERE e.peri_disponible IS DISTINCT FROM false
 ORDER BY i.peri_id, COALESCE(i.espm_id, 0), i.indi_version DESC;

CREATE OR REPLACE VIEW sigat.v_concepto_vigente AS
SELECT DISTINCT ON (c.lote_id, c.peri_id) c.*
  FROM sigat.concepto_aptitud c
  LEFT JOIN sigat.periodo_mtd_estado e ON e.peri_id = c.peri_id
 WHERE e.peri_disponible IS DISTINCT FROM false
 ORDER BY c.lote_id, c.peri_id, c.conc_version DESC;

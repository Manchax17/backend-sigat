-- Desglose de cada versión, incluidas las versiones históricas para trazabilidad.
CREATE VIEW sigat.v_desglose_lectura_especie AS
SELECT d.lect_id, d.lect_espm_id, e.espm_descripcion, e.espm_tipo, d.lect_conteo
  FROM sigat.lectura_trampa_especie d
  JOIN sigat.especie_mosca e ON e.espm_id = d.lect_espm_id;

-- Serie por especie; el MTD global conserva su vista y contrato anteriores.
CREATE VIEW sigat.v_mtd_serie_lote_especie AS
SELECT p.lote_id, p.peri_id, p.peri_inicio, p.peri_fin,
       i.espm_id, e.espm_descripcion AS especie, i.indi_valor AS mtd,
       i.indi_moscas AS moscas, i.indi_trampas AS trampas,
       i.indi_dias_exposicion AS dias_exposicion, i.indi_umbral_aplicado AS umbral,
       i.indi_resultado_contraste AS contraste, es.esce_descripcion AS escenario
  FROM sigat.periodo_trampeo p
  JOIN sigat.v_mtd_vigente i ON i.peri_id = p.peri_id AND i.espm_id IS NOT NULL
  JOIN sigat.especie_mosca e ON e.espm_id = i.espm_id
  LEFT JOIN sigat.escenario_trampeo es ON es.esce_id = i.esce_id;

-- Desglose opcional por versión de lectura; las lecturas históricas no se modifican.
CREATE TABLE sigat.lectura_trampa_especie (
    lect_id uuid NOT NULL REFERENCES sigat.lectura_trampa (lect_id),
    lect_espm_id integer NOT NULL REFERENCES sigat.especie_mosca (espm_id),
    lect_conteo integer NOT NULL CHECK (lect_conteo > 0),
    PRIMARY KEY (lect_id, lect_espm_id)
);

CREATE INDEX ix_lectura_trampa_especie_espm ON sigat.lectura_trampa_especie (lect_espm_id);

CREATE TRIGGER trg_lectura_trampa_especie_ro
BEFORE UPDATE OR DELETE ON sigat.lectura_trampa_especie
FOR EACH ROW EXECUTE FUNCTION sigat.fn_bloquear_modificacion();

CREATE TRIGGER trg_lectura_trampa_especie_notruncate
BEFORE TRUNCATE ON sigat.lectura_trampa_especie
FOR EACH STATEMENT EXECUTE FUNCTION sigat.fn_bloquear_truncate();

COMMENT ON TABLE sigat.lectura_trampa_especie IS
    'Conteos positivos por especie y versión de lectura. Sin filas no hay desglose registrado.';

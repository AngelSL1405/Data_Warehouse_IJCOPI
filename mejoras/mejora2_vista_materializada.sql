-- Mejora 2 (Proyecto asignado: Data Warehouse de agua CDMX)
-- Crea la vista materializada mv_consumo_colonia_bimestre para precalcular
-- la consulta más costosa del tablero (Tabla 7, Sección 5.9 del manuscrito:
-- 101.3 ms promedio, p95 125.4 ms al recorrer las 70,886 filas de fact_consumo_agua).
--
-- Ejecución desde PowerShell:
-- Get-Content mejora2_vista_materializada.sql | docker exec -i data_warehouse_cdmx psql -U postgres -d data_warehouse

\echo '=== PASO 1: Medicion ANTES (consulta original sobre fact_consumo_agua) ==='
EXPLAIN (ANALYZE, BUFFERS)
SELECT u.id_ubicacion, u.alcaldia, u.colonia, t.anio, t.bimestre,
       SUM(f.consumo_total) AS total_agua
FROM fact_consumo_agua f
JOIN dim_ubicacion u ON f.id_ubicacion = u.id_ubicacion
JOIN dim_tiempo t    ON f.id_tiempo    = t.id_tiempo
GROUP BY u.id_ubicacion, u.alcaldia, u.colonia, t.anio, t.bimestre
ORDER BY total_agua DESC;

\echo '=== PASO 2: Creacion de la vista materializada e indice unico ==='
DROP MATERIALIZED VIEW IF EXISTS mv_consumo_colonia_bimestre;

CREATE MATERIALIZED VIEW mv_consumo_colonia_bimestre AS
SELECT u.id_ubicacion, u.alcaldia, u.colonia, t.anio, t.bimestre,
       SUM(f.consumo_total) AS total_agua
FROM fact_consumo_agua f
JOIN dim_ubicacion u ON f.id_ubicacion = u.id_ubicacion
JOIN dim_tiempo t    ON f.id_tiempo    = t.id_tiempo
GROUP BY u.id_ubicacion, u.alcaldia, u.colonia, t.anio, t.bimestre;

CREATE UNIQUE INDEX uq_mv_colonia_bimestre
    ON mv_consumo_colonia_bimestre (id_ubicacion, anio, bimestre);

ANALYZE mv_consumo_colonia_bimestre;

\echo '=== PASO 3: Medicion DESPUES (consulta leyendo la vista materializada) ==='
EXPLAIN (ANALYZE, BUFFERS)
SELECT id_ubicacion, alcaldia, colonia, anio, bimestre, total_agua
FROM mv_consumo_colonia_bimestre
ORDER BY total_agua DESC;

\echo '=== PASO 4: Verificacion de equivalencia exacta (ambos conteos deben ser 0) ==='
WITH original AS (
    SELECT u.id_ubicacion, u.alcaldia, u.colonia, t.anio, t.bimestre,
           SUM(f.consumo_total) AS total_agua
    FROM fact_consumo_agua f
    JOIN dim_ubicacion u ON f.id_ubicacion = u.id_ubicacion
    JOIN dim_tiempo t    ON f.id_tiempo    = t.id_tiempo
    GROUP BY u.id_ubicacion, u.alcaldia, u.colonia, t.anio, t.bimestre
)
SELECT
    (SELECT COUNT(*) FROM (SELECT * FROM original EXCEPT SELECT * FROM mv_consumo_colonia_bimestre) d1) AS solo_en_original,
    (SELECT COUNT(*) FROM (SELECT * FROM mv_consumo_colonia_bimestre EXCEPT SELECT * FROM original) d2) AS solo_en_vista,
    (SELECT COUNT(*) FROM mv_consumo_colonia_bimestre) AS filas_en_vista;

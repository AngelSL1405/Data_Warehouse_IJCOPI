# Análisis de Normalización del Proyecto Asignado (`Data_Warehouse_IJCOPI`)

Documento de apoyo para el Segundo Parcial (punto 6): formas normales de las dimensiones del
almacén de consumo de agua de la Ciudad de México, dependencias funcionales conservadas y
justificación de la desnormalización dimensional.

## 1. Esquema en estrella analizado

Base PostgreSQL 16 (`data_warehouse`, puerto 5433):
- **Tablas de hechos:** `fact_consumo_agua` (70,886 filas) y `fact_clima` (181 filas).
- **Tablas de dimensiones:** `dim_tiempo` (181 filas), `dim_ubicacion` (1,553 filas), `dim_indice_des` (4 filas) y `dim_ubicacion_adyacencia`.

## 2. Formas normales por tabla de dimensión

| Tabla | Llave primaria | Dependencias funcionales (DF) relevantes | Forma normal alcanzada | ¿Por qué se diseñó así? |
|---|---|---|---|---|
| `dim_indice_des` | `id_indice_des` | `id_indice_des → indice_desarrollo` (`ALTO`, `MEDIO`, `BAJO`, `POPULAR`) | **3FN / FNBC** | Catálogo ordinal pequeño (4 filas) sin dependencias transitivas. |
| `dim_tiempo` | `id_tiempo` | `id_tiempo → fecha`; `fecha → anio, mes, bimestre, dia` (transitiva: `id_tiempo → fecha → mes → bimestre`) | **2FN** (no 3FN) | Desnormalización intencional de Kimball: permite filtrar `WHERE bimestre = 2` o agrupar por `anio, bimestre` con un solo `JOIN` sin subtablas de meses/bimestres. |
| `dim_ubicacion` | `id_ubicacion` | `id_ubicacion → alcaldia, colonia, latitud, longitud`; la jerarquía territorial `colonia → alcaldia` (dentro de una misma clave territorial) se mantiene en la misma tabla | **2FN** (no 3FN) | En un esquema en estrella se evita normalizar `alcaldia` en una tabla aparte (esquema copo de nieve) para que las agregaciones territoriales sobre 70,886 hechos solo hagan un `JOIN` por dimensión. |
| `dim_ubicacion_adyacencia` | Par de ubicaciones vecinas | `(id_origen, id_destino) → distancia / relación` | **3FN / FNBC** | Tabla puente de adyacencia espacial (vecinos a ≤ 1,500 m) sin atributos no clave redundantes. |

## 3. Dependencias que sí se conservan (integridad del almacén)

1. **Integridad de grano en hechos:** `fact_consumo_agua` referencia las llaves sustitutas (`id_tiempo`, `id_ubicacion`, `id_indice_des`) mediante llaves foráneas y sus cargas usan `INNER JOIN` contra las tres dimensiones (por eso los 216 registros con etiqueta `NA` se descartan en el ETL, Sección 3.4, Tabla 1).
2. **Dimensiones conformadas:** `dim_tiempo` es compartida por `fact_consumo_agua` y `fact_clima`, lo que permite la reunión por `(anio, bimestre)` de la consulta Q3 sin perder consistencia temporal.

## 4. Razón de la desnormalización dimensional

En un sistema transaccional (OLTP, como `recibo_citas`), la prioridad es evitar anomalías de actualización y mantener las tablas en **3FN / FNBC**. En cambio, un almacén de datos (OLAP, como `Data_Warehouse_IJCOPI`) es de **solo lectura tras la carga ETL**: las consultas dominantes recorren decenas de miles de hechos agrupando por jerarquías de tiempo y territorio. Mantener `dim_tiempo` y `dim_ubicacion` en **2FN** reduce el número de `JOIN` en cada consulta (profundidad constante de 1 salto desde la tabla de hechos) a costa de un espacio mínimo en disco.

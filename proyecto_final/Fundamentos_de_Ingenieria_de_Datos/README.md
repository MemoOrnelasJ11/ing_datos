# Proyecto final — Fundamentos de Ingeniería de Datos

**Equipo:** Bethzy Sarahi Salcido Toro (220443324) · Guillermo Fernando Ornelas Jimenez (225361237)

**Pregunta:** ¿Cuánto debería ganar al año (USD) una persona que trabaja en datos e IA, según su puesto,
experiencia, país, modalidad y tamaño de empresa?
**Opción B · Modelo** (regresión con scikit-learn), con un apartado de analytics en la app.

## Cómo correrlo

```bash
pip install pandas pyarrow duckdb scikit-learn==1.9.1 joblib matplotlib kaggle   # pipeline
```

Ejecutar los notebooks de `Codes/` **en orden** (desde la carpeta `Codes/`):

| # | Notebook | Capa | Resultado |
|---|---|---|---|
| 1 | `INGESTA.ipynb` | RAW | `Datasets_raw/.../salaries.csv` y `raw_salarios` en `base_datos.db` |
| 2 | `EXTRACCION.ipynb` | EXTRACTED | `extracted_salarios`, `cdc_salarios.json`, `extraccion_log.jsonl` |
| 3 | `TRANSFORMACION.ipynb` | TRANSFORMED | `transformed_salarios.parquet`, bitácora, calidad, lineage |
| 4 | `MODELADO.ipynb` | SERVING | `serving.db` (esquema estrella) y su copia en `streamlit/` |
| 5 | `MODELO_PREDICTIVO.ipynb` | Modelo | `streamlit/modelo.joblib` |

## App

```bash
cd streamlit
pip install -r requirements.txt
streamlit run app.py
```

Pestañas: **Predicción** (formulario → salario estimado y rango), **Analytics** (7 gráficas con filtros)
y **El modelo** (métricas, real vs. predicho, importancia de variables y comparación de modelos).

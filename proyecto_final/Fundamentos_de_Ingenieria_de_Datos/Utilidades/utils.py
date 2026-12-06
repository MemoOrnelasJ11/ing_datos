"""
utils.py — Utilidades del Proyecto final de Fundamentos de Ingeniería de Datos.

Aquí vive toda la mecánica reutilizable del pipeline (rutas, logs, ingesta, transformación,
modelado y catálogos). Las REGLAS y DECISIONES de cada capa se escriben en su notebook
(Codes/*.ipynb); este archivo solo guarda las funciones que esos notebooks usan.

Todas las rutas son relativas a la carpeta del proyecto (BASE_DIR), así el pipeline corre
en cualquier computadora sin cambiar nada.
"""
import os
import re
import glob
import json
import time
import shutil
import sqlite3
from pathlib import Path
from datetime import datetime

import pandas as pd

# ═════════════════════════════════════════════════════════════════════════════
# RUTAS (relativas a la carpeta del proyecto)
# ═════════════════════════════════════════════════════════════════════════════
BASE_DIR = Path(__file__).resolve().parent.parent

# RAW
RUTA_INGESTA       = BASE_DIR / "Ingesta_de_Datos"
RUTA_DATASETS_RAW  = RUTA_INGESTA / "Datasets_raw"
RUTA_BASE_DATOS    = RUTA_INGESTA / "Base_de_datos"
BASE_DATOS         = RUTA_BASE_DATOS / "base_datos.db"          # raw_<etiqueta>, extracted_<etiqueta>

# EXTRACTED
RUTA_EXTRACCION_LOGS = BASE_DIR / "Extraccion_de_Datos" / "Logs"
LOG_EXTRACCION       = RUTA_EXTRACCION_LOGS / "extraccion_log.jsonl"

# TRANSFORMED
RUTA_TRANSF_PROCESSED = BASE_DIR / "Transformacion_de_Datos" / "Processed"
RUTA_TRANSF_LOGS      = BASE_DIR / "Transformacion_de_Datos" / "Logs"
RUTA_TRANSF_REPORTES  = BASE_DIR / "Transformacion_de_Datos" / "Reportes"
LOG_TRANSF            = RUTA_TRANSF_LOGS / "transformacion_log.jsonl"

# SERVING
RUTA_MODELADO = BASE_DIR / "Modelado_de_Datos"
SERVING_DB    = RUTA_MODELADO / "serving.db"

# APP
RUTA_STREAMLIT = BASE_DIR / "streamlit"

# ═════════════════════════════════════════════════════════════════════════════
# DATASET DEL PROYECTO
# ═════════════════════════════════════════════════════════════════════════════
# etiqueta -> metadatos de la fuente. La etiqueta da nombre a todas las tablas y archivos.
DATASETS = {
    "salarios": {
        "nombre":   "Salaries for Data Science Jobs",
        "kaggle":   "adilshamim8/salaries-for-data-science-jobs",
        "url":      "https://www.kaggle.com/datasets/adilshamim8/salaries-for-data-science-jobs",
        "archivo":  "salaries.csv",
        "formato":  "CSV",
    },
}
ETIQUETAS = list(DATASETS.keys())


def rel(ruta):
    """Ruta relativa a la carpeta del proyecto (para imprimir sin rutas de una sola computadora)."""
    try:
        return str(Path(ruta).resolve().relative_to(BASE_DIR))
    except ValueError:
        return str(ruta)


def crear_carpetas():
    """Crea todas las carpetas del pipeline (si ya existen, no pasa nada)."""
    for p in (RUTA_DATASETS_RAW, RUTA_BASE_DATOS, RUTA_EXTRACCION_LOGS, RUTA_TRANSF_PROCESSED,
              RUTA_TRANSF_LOGS, RUTA_TRANSF_REPORTES, RUTA_MODELADO, RUTA_STREAMLIT):
        p.mkdir(parents=True, exist_ok=True)


# ═════════════════════════════════════════════════════════════════════════════
# LOGS (libreta de estado CDC + diario JSONL)
# ═════════════════════════════════════════════════════════════════════════════
class logs:
    @staticmethod
    def crear_cdc(ruta, etiqueta=None, reemplazar=False, **estado):
        """Lee/crea/actualiza un JSON de estado (cdc_<etiqueta>.json o lineage)."""
        ruta = Path(ruta)
        ruta.parent.mkdir(parents=True, exist_ok=True)
        actual = {}
        if ruta.exists() and not reemplazar:
            with open(ruta, encoding="utf-8") as f:
                actual = json.load(f)
        if estado or reemplazar or not ruta.exists():
            if etiqueta:
                actual["etiqueta"] = etiqueta
            actual.update(estado)
            actual["actualizado_en"] = datetime.now().isoformat(timespec="seconds")
            with open(ruta, "w", encoding="utf-8") as f:
                json.dump(actual, f, indent=2, ensure_ascii=False, default=str)
        return actual

    @staticmethod
    def escribir_log(ruta, **evento):
        """Agrega una línea JSON con timestamp al diario (append)."""
        ruta = Path(ruta)
        ruta.parent.mkdir(parents=True, exist_ok=True)
        registro = {"timestamp": datetime.now().isoformat(timespec="seconds"), **evento}
        with open(ruta, "a", encoding="utf-8") as f:
            f.write(json.dumps(registro, ensure_ascii=False, default=str) + "\n")


# ═════════════════════════════════════════════════════════════════════════════
# INGESTA (capa RAW)
# ═════════════════════════════════════════════════════════════════════════════
class ingesta:
    @staticmethod
    def carpeta_dataset(etiqueta):
        """Datasets_raw/<fuente>/ — la fuente es el ref de Kaggle con '/' -> '_'."""
        return RUTA_DATASETS_RAW / DATASETS[etiqueta]["kaggle"].replace("/", "_")

    @staticmethod
    def descargar(etiqueta, forzar=False):
        """Descarga el CSV desde Kaggle a Datasets_raw/<fuente>/.
        Si el CSV ya está descargado no lo vuelve a bajar (a menos que forzar=True).
        Requiere `pip install kaggle` y el token en ~/.kaggle/kaggle.json."""
        cfg = DATASETS[etiqueta]
        carpeta = ingesta.carpeta_dataset(etiqueta)
        csv = carpeta / cfg["archivo"]
        if csv.exists() and not forzar:
            print(f"[{etiqueta}] '{cfg['kaggle']}' ya está descargado en {rel(carpeta)}")
            return csv
        from kaggle.api.kaggle_api_extended import KaggleApi  # import aquí: solo se necesita al descargar
        api = KaggleApi()
        api.authenticate()
        carpeta.mkdir(parents=True, exist_ok=True)
        print(f"[{etiqueta}] Descargando {cfg['kaggle']} ...")
        api.dataset_download_files(cfg["kaggle"], path=str(carpeta), unzip=True, quiet=True)
        if not csv.exists():
            raise FileNotFoundError(f"La descarga terminó pero no existe {rel(csv)}")
        print(f"[{etiqueta}] Descarga exitosa en {rel(carpeta)}")
        return csv

    @staticmethod
    def leer_csv(ruta):
        try:
            return pd.read_csv(ruta)
        except UnicodeDecodeError:
            return pd.read_csv(ruta, encoding="latin-1")

    @staticmethod
    def cargar_raw(df, etiqueta, ruta_db=None):
        """Guarda el DataFrame tal como llegó en la tabla raw_<etiqueta> (SQLite, reemplaza)."""
        ruta_db = Path(ruta_db or BASE_DATOS)
        ruta_db.parent.mkdir(parents=True, exist_ok=True)
        con = sqlite3.connect(ruta_db)
        df.to_sql(f"raw_{etiqueta}", con, if_exists="replace", index=False)
        con.close()

    @staticmethod
    def listar_tablas(ruta_db=None):
        """Tablas de base_datos.db con su capa, filas y columnas."""
        ruta_db = Path(ruta_db or BASE_DATOS)
        con = sqlite3.connect(f"file:{ruta_db}?mode=ro", uri=True)
        tablas = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
        filas = []
        for t in tablas:
            n = con.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0]
            c = len(con.execute(f'SELECT * FROM "{t}" LIMIT 0').description)
            filas.append({"tabla": t, "capa": t.split("_")[0].upper(), "filas": n, "columnas": c})
        con.close()
        return pd.DataFrame(filas)


# ═════════════════════════════════════════════════════════════════════════════
# TRANSFORMACIÓN (capa TRANSFORMED)
# ═════════════════════════════════════════════════════════════════════════════
class transformacion:
    """Mecánica genérica de la capa TRANSFORMED (bitácora, limpieza, calidad y validación)."""

    @staticmethod
    def registrar(bitacora, paso, filas_antes, filas_despues, filas_afectadas, decision, justificacion, columnas=None):
        """Agrega un paso a la bitácora con filas antes, después, afectadas y eliminadas."""
        bitacora.append({
            "paso": len(bitacora) + 1,
            "transformacion": paso,
            "columnas": ", ".join(columnas) if columnas else "",
            "filas_antes": int(filas_antes),
            "filas_despues": int(filas_despues),
            "filas_eliminadas": int(filas_antes - filas_despues),
            "filas_afectadas": int(filas_afectadas),
            "decision": decision,
            "justificacion": justificacion,
            "timestamp": datetime.now().isoformat(timespec="seconds"),
        })

    @staticmethod
    def limpiar_texto(df, columnas, mayusculas=()):
        """strip + colapsa espacios dobles; pasa a MAYÚSCULAS las columnas de códigos.
        Regresa (df, filas_afectadas)."""
        df = df.copy()
        cambio = pd.Series(False, index=df.index)
        for c in columnas:
            original = df[c]
            limpio = original.astype("string").str.strip().str.replace(r"\s+", " ", regex=True)
            if c in mayusculas:
                limpio = limpio.str.upper()
            cambio |= (limpio.fillna("<NA>") != original.astype("string").fillna("<NA>"))
            df[c] = limpio
        return df, int(cambio.sum())

    @staticmethod
    def medir_calidad(df, columnas, obligatorias, reglas):
        """Completitud, unicidad y consistencia. Regresa {(dimension, metrica): valor}."""
        m = {("General", "filas"): len(df)}
        for c in columnas:
            m[("Completitud", f"nulos_{c}")] = int(df[c].isna().sum())
        m[("Completitud", "nulos_totales")] = int(df[columnas].isna().sum().sum())
        m[("Completitud", "filas_con_nulo_en_obligatorias")] = int(df[obligatorias].isna().any(axis=1).sum())
        m[("Unicidad", "duplicados_exactos")] = int(df.duplicated(subset=columnas).sum())
        for nombre, regla in reglas.items():
            m[("Consistencia", nombre)] = int(regla(df).fillna(False).sum())
        return m

    @staticmethod
    def tabla_calidad(antes, despues):
        """Tabla antes vs. después a partir de dos salidas de medir_calidad."""
        filas = []
        for (dim, met), v_antes in antes.items():
            v_desp = despues.get((dim, met))
            filas.append({"dimension": dim, "metrica": met, "antes": v_antes, "despues": v_desp,
                          "diferencia": None if v_desp is None else v_desp - v_antes})
        return pd.DataFrame(filas)

    @staticmethod
    def validar_duckdb(ruta_parquet, obligatorias):
        """DESCRIBE del Parquet + conteo de filas y nulos en columnas obligatorias, con DuckDB."""
        import duckdb
        ruta = str(ruta_parquet)
        con = duckdb.connect()
        esquema = con.execute(f"DESCRIBE SELECT * FROM read_parquet('{ruta}')").df()
        nulos = ", ".join(f'SUM(CASE WHEN "{c}" IS NULL THEN 1 ELSE 0 END) AS nulos_{c}' for c in obligatorias)
        conteo = con.execute(f"SELECT COUNT(*) AS filas, {nulos} FROM read_parquet('{ruta}')").df()
        con.close()
        return esquema, conteo


# ═════════════════════════════════════════════════════════════════════════════
# MODELADO (capa SERVING: esquema estrella en DuckDB)
# ═════════════════════════════════════════════════════════════════════════════
class modelado:
    @staticmethod
    def parquet(etiqueta):
        return RUTA_TRANSF_PROCESSED / f"transformed_{etiqueta}.parquet"

    @staticmethod
    def crear_vista(con, etiqueta):
        """Vista TEMPORAL base_<etiqueta> sobre el Parquet (serving.db no guarda rutas locales)."""
        con.execute(f"CREATE OR REPLACE TEMP VIEW base_{etiqueta} AS "
                    f"SELECT * FROM read_parquet('{modelado.parquet(etiqueta)}')")
        return f"base_{etiqueta}"

    @staticmethod
    def repeticiones(con, tabla, columnas):
        """Filas totales y valores distintos por columna: lo que se repite puede ser dimensión."""
        partes = ", ".join(f'COUNT(DISTINCT "{c}") AS "{c}"' for c in columnas)
        df = con.sql(f"SELECT COUNT(*) AS filas, {partes} FROM {tabla}").df().T.reset_index()
        df.columns = ["columna", "valores_distintos"]
        total = int(df.loc[df["columna"] == "filas", "valores_distintos"].iloc[0])
        df["pct_de_filas"] = (df["valores_distintos"] / total * 100).round(2)
        df["veces_que_se_repite_en_promedio"] = (total / df["valores_distintos"]).round(1)
        return df

    @staticmethod
    def borrar_tablas(con, tablas):
        for t in tablas:
            con.execute(f"DROP TABLE IF EXISTS {t}")

    @staticmethod
    def esquema_tabla(con, tabla):
        cols = con.sql(f"DESCRIBE {tabla}").df()[["column_name", "column_type", "null", "key"]]
        cols.insert(0, "tabla", tabla)
        return cols

    @staticmethod
    def validar(con, tabla_plana, tabla_hechos, medida_plana, medida_hechos):
        """Filas y suma de la medida principal: tabla plana contra tabla de hechos."""
        df = con.sql(f"""
            SELECT (SELECT COUNT(*) FROM {tabla_plana})                      AS filas_tabla_plana,
                   (SELECT COUNT(*) FROM {tabla_hechos})                     AS filas_hechos,
                   (SELECT SUM({medida_plana})::BIGINT  FROM {tabla_plana})  AS suma_tabla_plana,
                   (SELECT SUM({medida_hechos})::BIGINT FROM {tabla_hechos}) AS suma_hechos
        """).df()
        df["cuadra"] = (df["filas_tabla_plana"] == df["filas_hechos"]) & (df["suma_tabla_plana"] == df["suma_hechos"])
        return df

    @staticmethod
    def huerfanas(con, tabla_hechos, relaciones):
        """Filas de hechos sin pareja en alguna dimensión (debe ser 0)."""
        joins, condiciones = [], []
        for i, (fk, dim, pk) in enumerate(relaciones):
            joins.append(f"LEFT JOIN {dim} AS d{i} ON d{i}.{pk} = f.{fk}")
            condiciones.append(f"d{i}.{pk} IS NULL")
        return con.sql(f"SELECT COUNT(*) AS filas_huerfanas FROM {tabla_hechos} AS f "
                       f"{' '.join(joins)} WHERE {' OR '.join(condiciones)}").df()

    @staticmethod
    def ver_serving(ruta=None):
        """Tablas de serving.db con filas y columnas."""
        import duckdb
        ruta = Path(ruta or SERVING_DB)
        con = duckdb.connect(str(ruta), read_only=True)
        nombres = [r[0] for r in con.sql("SELECT table_name FROM duckdb_tables() ORDER BY table_name").fetchall()]
        filas = []
        for t in nombres:
            n = con.sql(f'SELECT COUNT(*) FROM "{t}"').fetchall()[0][0]
            c = len(con.sql(f'SELECT * FROM "{t}" LIMIT 0').columns)
            filas.append({"tabla": t, "tipo": "hechos" if t.startswith("fact_") else "dimensión", "filas": n, "columnas": c})
        con.close()
        return pd.DataFrame(filas)


# ═════════════════════════════════════════════════════════════════════════════
# CATÁLOGOS
# ═════════════════════════════════════════════════════════════════════════════
# Familias de puesto: reglas por palabra clave, en orden (gana la primera que coincide).
# Sirven para agrupar ~400 títulos en pocas familias comparables (para el modelo y las gráficas).
FAMILIAS_PUESTO = [
    ("Dirección y gestión",            r"\b(manager|director|head|vp|vice president|chief|lead|leader|president)\b"),
    ("Machine Learning e IA",          r"(machine learning|\bml\b|\bai\b|artificial intelligence|deep learning|\bnlp\b|computer vision|mlops|applied scientist|prompt)"),
    ("Ciencia de datos e investigación", r"(scientist|research|science)"),
    ("Ingeniería de datos",            r"(data engineer|analytics engineer|etl|big data|data architect|database|data platform|data infrastructure|data integration|data modeler|dataops|data operations)"),
    ("Análisis de datos y BI",         r"(analyst|analytics|business intelligence|\bbi\b|insight|reporting|power bi|tableau)"),
    ("Gobierno y gestión de datos",    r"(governance|data management|data quality|steward|data specialist|data strategist|data product|master data)"),
    ("Arquitectura, cloud y DevOps",   r"(architect|devops|cloud|platform|site reliability|infrastructure|systems|network|security)"),
    ("Ingeniería de software",         r"(software|developer|engineer|programmer|frontend|backend|full stack)"),
    ("Producto y consultoría",         r"(product|consultant|associate|specialist|advisor|strategist)"),
]


def familia_puesto(titulo):
    """Asigna la familia de un título de puesto usando FAMILIAS_PUESTO."""
    t = str(titulo).lower()
    for familia, patron in FAMILIAS_PUESTO:
        if re.search(patron, t):
            return familia
    return "Otro"


# ISO-2 -> (nombre en español, ISO-3, región). ISO-3 sirve para el mapa de la app.
PAISES = {
    'AD': ('Andorra', 'AND', 'Europa'),
    'AE': ('Emiratos Árabes Unidos', 'ARE', 'Asia'),
    'AM': ('Armenia', 'ARM', 'Asia'),
    'AR': ('Argentina', 'ARG', 'América Latina y Caribe'),
    'AS': ('Samoa Estadounidense', 'ASM', 'Oceanía'),
    'AT': ('Austria', 'AUT', 'Europa'),
    'AU': ('Australia', 'AUS', 'Oceanía'),
    'BA': ('Bosnia y Herzegovina', 'BIH', 'Europa'),
    'BE': ('Bélgica', 'BEL', 'Europa'),
    'BG': ('Bulgaria', 'BGR', 'Europa'),
    'BM': ('Islas Bermudas', 'BMU', 'América del Norte'),
    'BO': ('Bolivia', 'BOL', 'América Latina y Caribe'),
    'BR': ('Brasil', 'BRA', 'América Latina y Caribe'),
    'BS': ('Bahamas', 'BHS', 'América Latina y Caribe'),
    'CA': ('Canadá', 'CAN', 'América del Norte'),
    'CD': ('Congo (Rep. Dem.)', 'COD', 'África'),
    'CF': ('República Centroafricana', 'CAF', 'África'),
    'CH': ('Suiza', 'CHE', 'Europa'),
    'CL': ('Chile', 'CHL', 'América Latina y Caribe'),
    'CN': ('China', 'CHN', 'Asia'),
    'CO': ('Colombia', 'COL', 'América Latina y Caribe'),
    'CR': ('Costa Rica', 'CRI', 'América Latina y Caribe'),
    'CY': ('Chipre', 'CYP', 'Asia'),
    'CZ': ('Chequia', 'CZE', 'Europa'),
    'DE': ('Alemania', 'DEU', 'Europa'),
    'DK': ('Dinamarca', 'DNK', 'Europa'),
    'DO': ('República Dominicana', 'DOM', 'América Latina y Caribe'),
    'DZ': ('Argelia', 'DZA', 'África'),
    'EC': ('Ecuador', 'ECU', 'América Latina y Caribe'),
    'EE': ('Estonia', 'EST', 'Europa'),
    'EG': ('Egipto', 'EGY', 'África'),
    'ES': ('España', 'ESP', 'Europa'),
    'FI': ('Finlandia', 'FIN', 'Europa'),
    'FR': ('Francia', 'FRA', 'Europa'),
    'GB': ('Reino Unido', 'GBR', 'Europa'),
    'GE': ('Georgia', 'GEO', 'Asia'),
    'GH': ('Ghana', 'GHA', 'África'),
    'GI': ('Gibraltar', 'GIB', 'Europa'),
    'GR': ('Grecia', 'GRC', 'Europa'),
    'GT': ('Guatemala', 'GTM', 'América Latina y Caribe'),
    'HK': ('Hong Kong', 'HKG', 'Asia'),
    'HN': ('Honduras', 'HND', 'América Latina y Caribe'),
    'HR': ('Croacia', 'HRV', 'Europa'),
    'HU': ('Hungría', 'HUN', 'Europa'),
    'ID': ('Indonesia', 'IDN', 'Asia'),
    'IE': ('Irlanda', 'IRL', 'Europa'),
    'IL': ('Israel', 'ISR', 'Asia'),
    'IN': ('India', 'IND', 'Asia'),
    'IQ': ('Irak', 'IRQ', 'Asia'),
    'IR': ('Irán', 'IRN', 'Asia'),
    'IT': ('Italia', 'ITA', 'Europa'),
    'JE': ('Jersey', 'JEY', 'Europa'),
    'JM': ('Jamaica', 'JAM', 'América Latina y Caribe'),
    'JO': ('Jordania', 'JOR', 'Asia'),
    'JP': ('Japón', 'JPN', 'Asia'),
    'KE': ('Kenia', 'KEN', 'África'),
    'KR': ('Corea del Sur', 'KOR', 'Asia'),
    'KW': ('Kuwait', 'KWT', 'Asia'),
    'LB': ('Líbano', 'LBN', 'Asia'),
    'LS': ('Lesoto', 'LSO', 'África'),
    'LT': ('Lituania', 'LTU', 'Europa'),
    'LU': ('Luxemburgo', 'LUX', 'Europa'),
    'LV': ('Letonia', 'LVA', 'Europa'),
    'MD': ('Moldavia', 'MDA', 'Europa'),
    'MK': ('Macedonia del Norte', 'MKD', 'Europa'),
    'ML': ('Malí', 'MLI', 'África'),
    'MT': ('Malta', 'MLT', 'Europa'),
    'MU': ('Mauricio', 'MUS', 'África'),
    'MX': ('México', 'MEX', 'América Latina y Caribe'),
    'MY': ('Malasia', 'MYS', 'Asia'),
    'NG': ('Nigeria', 'NGA', 'África'),
    'NL': ('Países Bajos', 'NLD', 'Europa'),
    'NO': ('Noruega', 'NOR', 'Europa'),
    'NZ': ('Nueva Zelanda', 'NZL', 'Oceanía'),
    'OM': ('Omán', 'OMN', 'Asia'),
    'PA': ('Panamá', 'PAN', 'América Latina y Caribe'),
    'PE': ('Perú', 'PER', 'América Latina y Caribe'),
    'PH': ('Filipinas', 'PHL', 'Asia'),
    'PK': ('Pakistán', 'PAK', 'Asia'),
    'PL': ('Polonia', 'POL', 'Europa'),
    'PR': ('Puerto Rico', 'PRI', 'América Latina y Caribe'),
    'PT': ('Portugal', 'PRT', 'Europa'),
    'QA': ('Catar', 'QAT', 'Asia'),
    'RO': ('Rumanía', 'ROU', 'Europa'),
    'RS': ('Serbia', 'SRB', 'Europa'),
    'RU': ('Rusia', 'RUS', 'Europa'),
    'RW': ('Ruanda', 'RWA', 'África'),
    'SA': ('Arabia Saudí', 'SAU', 'Asia'),
    'SE': ('Suecia', 'SWE', 'Europa'),
    'SG': ('Singapur', 'SGP', 'Asia'),
    'SI': ('Eslovenia', 'SVN', 'Europa'),
    'SK': ('Eslovaquia', 'SVK', 'Europa'),
    'SV': ('El Salvador', 'SLV', 'América Latina y Caribe'),
    'TH': ('Tailandia', 'THA', 'Asia'),
    'TN': ('Túnez', 'TUN', 'África'),
    'TR': ('Turquía', 'TUR', 'Asia'),
    'TW': ('Taiwán', 'TWN', 'Asia'),
    'UA': ('Ucrania', 'UKR', 'Europa'),
    'UG': ('Uganda', 'UGA', 'África'),
    'US': ('Estados Unidos', 'USA', 'América del Norte'),
    'UZ': ('Uzbekistán', 'UZB', 'Asia'),
    'VE': ('Venezuela', 'VEN', 'América Latina y Caribe'),
    'VN': ('Vietnam', 'VNM', 'Asia'),
    'XK': ('Kosovo', 'XKX', 'Europa'),
    'ZA': ('Sudáfrica', 'ZAF', 'África'),
    'ZM': ('Zambia', 'ZMB', 'África'),
}


def pais(codigo):
    """(nombre, iso3, region) de un código ISO-2; si no está en el catálogo regresa el código."""
    return PAISES.get(str(codigo), (str(codigo), None, "Otro"))

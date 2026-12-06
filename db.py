# -*- coding: utf-8 -*-
"""
db.py  —  Conexión a las bases de datos de AGRAMORI.

AGRAMORI usa TRES tipos de base de datos (todas en Turso):
  1. CONTROL   : usuarios, roles, lista de fincas y qué usuario ve cada finca.
  2. CATALOGO  : el catálogo maestro común (actividades, matriz, áreas, rubros...).
  3. FINCA     : una base POR FINCA (F01, F02, ...) con sus propios datos.

Las direcciones y claves NO van en el código: van en .streamlit/secrets.toml
(en tu PC) o en los "Secrets" de Streamlit Cloud. Ejemplo en secrets.toml.ejemplo

TRUCO PARA PROBAR SIN INTERNET: si la URL empieza por "file:" (por ejemplo
"file:pruebas/control.db") se usa un archivo SQLite local en vez de Turso.
Así puedes probar todo en tu computador antes de tocar la nube.
"""
import sqlite3
import time
from pathlib import Path

import pandas as pd


# ----------------------------------------------------------------------
# Conectar
# ----------------------------------------------------------------------
def conectar_url(url, token=None):
    """Abre una conexión a Turso o, si la URL empieza por 'file:', a un SQLite local."""
    if url.startswith("file:"):
        ruta = Path(url[len("file:"):])
        ruta.parent.mkdir(parents=True, exist_ok=True)
        return sqlite3.connect(str(ruta), check_same_thread=False)
    import turso_serverless  # misma librería que usa AGROKAHAI (no requiere compilar)
    return turso_serverless.connect(url, auth_token=token)


def conectar_desde_secretos(secretos, nombre, finca=None):
    """
    secretos : st.secrets (en la app) o un diccionario leído del toml (en scripts).
    nombre   : "control", "catalogo" o "fincas".
    finca    : código de la finca (ej. "F01") cuando nombre == "fincas".
    """
    bloque = secretos[nombre] if finca is None else secretos[nombre][finca]
    return conectar_url(bloque["url"], bloque.get("token"))


# ----------------------------------------------------------------------
# Leer y escribir (mismas ideas que en AGROKAHAI: con reintentos)
# ----------------------------------------------------------------------
def leer_sql(con, consulta, parametros=None):
    """Ejecuta un SELECT y devuelve un DataFrame. Reintenta 3 veces si Turso se corta."""
    ultimo_error = None
    for intento in range(3):
        try:
            cur = con.execute(consulta, tuple(parametros) if parametros else ())
            columnas = [d[0] for d in cur.description]
            return pd.DataFrame(cur.fetchall(), columns=columnas)
        except Exception as e:  # corte momentáneo de la nube: se reintenta
            ultimo_error = e
            time.sleep(1 + intento)
    raise ultimo_error


def ejecutar(con, consulta, parametros=None):
    """Ejecuta un INSERT/UPDATE/DELETE y guarda (commit)."""
    con.execute(consulta, tuple(parametros) if parametros else ())
    con.commit()


def nativo(valor):
    """Turso solo acepta tipos nativos de Python (no numpy). Esto los convierte."""
    if valor is None:
        return None
    if isinstance(valor, float) and pd.isna(valor):
        return None
    if hasattr(valor, "item"):  # numpy.int64, numpy.float64...
        return valor.item()
    return valor


def reemplazar_tabla(con, df, tabla):
    """
    Borra el CONTENIDO de una tabla (que ya existe con su esquema) y sube las filas
    del DataFrame. Todo o nada: si algo falla, la tabla queda como estaba.
    Solo se usa para tablas de configuración (catálogo, ubicaciones...), nunca
    para los registros de campo.
    """
    columnas = list(df.columns)
    marcas = ", ".join(["?"] * len(columnas))
    nombres = ", ".join(f'"{c}"' for c in columnas)
    filas = [tuple(nativo(v) for v in fila) for fila in df.itertuples(index=False, name=None)]
    con.execute("BEGIN")
    try:
        con.execute(f'DELETE FROM "{tabla}"')
        if filas:
            con.executemany(f'INSERT INTO "{tabla}" ({nombres}) VALUES ({marcas})', filas)
        con.commit()
    except Exception:
        try:
            con.rollback()
        except Exception:
            pass
        raise

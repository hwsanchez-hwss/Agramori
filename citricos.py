# -*- coding: utf-8 -*-
"""
citricos.py  —  Módulo de MONITOREO CÍTRICOS de AGRAMORI (antes app JP_Citrus).

Mismas fórmulas de JP_Citrus (worker.js → calcular / nivel) y de su Excel
INFORME_TECNICO_CITRICOS (hoja SESIONES):

  meta de árboles   = redondeo hacia arriba(árboles del lote × % de muestreo)
  campo de lupa     = árboles evaluados × frutos por árbol (c1) × factor lupa (c2)
  índice blanco     = ácaros blancos contados (terminal+canica+pinpón+tenis) ÷ campo de lupa
  índice tostador   = ácaros tostadores contados ÷ campo de lupa
  UMBRAL DE ACCIÓN  = índice blanco + índice tostador        → semáforo ácaros
  incidencias       = % de árboles evaluados con presencia
  antracnosis       = árboles con antracnosis ÷ árboles en caída de pétalo
  semáforo          = ROJO si valor ≥ aplicación; AMARILLO si ≥ alerta; si no VERDE

Los parámetros bajan en cascada:  VISITA → LOTE → FINCA  (vacío = el del nivel de arriba).
Índices y semáforos NO se guardan: siempre se calculan desde los árboles.
"""
import math
import uuid
from datetime import datetime

import pandas as pd

from db import ejecutar, leer_sql

TAMANOS = ["terminal", "canica", "pinpon", "tenis"]
CONTEOS = [f"{t}_{tam}" for tam in TAMANOS for t in ("ab", "at")]   # ab_terminal, at_terminal, ...
SI_NO = ["mg_hoja", "mg_fruto", "flor", "afidos", "diaphorina", "trips",
         "caida_petalo_limpia", "caida_petalo_antracnosis"]
NOMBRES = {
    "ab_terminal": "AB Terminal", "at_terminal": "AT Terminal", "ab_canica": "AB Canica", "at_canica": "AT Canica",
    "ab_pinpon": "AB Pinpón", "at_pinpon": "AT Pinpón", "ab_tenis": "AB Tenis", "at_tenis": "AT Tenis",
    "mg_hoja": "MG Hoja", "mg_fruto": "MG Fruto", "flor": "Flor", "afidos": "Áfidos", "diaphorina": "Diaphorina",
    "trips": "Trips", "caida_petalo_limpia": "Caída pétalo limpia", "caida_petalo_antracnosis": "Caída pétalo antracnosis",
}

# Parámetros de la finca (valores por defecto = los de JP_Citrus)
PARAMETROS = {
    "frutos_por_arbol": (4, "Frutos evaluados por árbol (constante 1)"),
    "factor_lupa": (1.8, "Factor campo de lupa (constante 2)"),
    "pct_muestreo": (0.05, "% de muestreo (0,05 = 5%)"),
    "acaros_alerta": (0.30, "Ácaros: nivel de alerta"),
    "acaros_aplicacion": (0.60, "Ácaros: nivel de aplicación"),
    "diaph_alerta": (0.001, "Diaphorina: alerta"),
    "diaph_aplicacion": (0.05, "Diaphorina: aplicación"),
    "afidos_alerta": (0.10, "Áfidos: alerta"),
    "afidos_aplicacion": (0.25, "Áfidos: aplicación"),
    "trips_alerta": (0.10, "Trips: alerta"),
    "trips_aplicacion": (0.20, "Trips: aplicación"),
    "antrac_alerta": (0.05, "Antracnosis (sobre caída de pétalo): alerta"),
    "antrac_aplicacion": (0.10, "Antracnosis (sobre caída de pétalo): aplicación"),
}
OPCIONES_MUESTREO = [0.03, 0.035, 0.04, 0.045, 0.05]

_cols_conteo = ", ".join(f"{c} INTEGER NOT NULL DEFAULT 0" for c in CONTEOS)
_cols_si_no = ", ".join(f"{c} INTEGER NOT NULL DEFAULT 0" for c in SI_NO)
TABLAS_CITRICOS = [
    "CREATE TABLE IF NOT EXISTS cit_parametros (clave TEXT PRIMARY KEY, valor REAL)",
    # Ajustes por lote (vacío = el de la finca). Los árboles del lote salen de ubicaciones.n_plantas
    """CREATE TABLE IF NOT EXISTS cit_lotes (
        ubicacion TEXT PRIMARY KEY, pct_muestreo REAL, frutos_por_arbol REAL, factor_lupa REAL)""",
    """CREATE TABLE IF NOT EXISTS cit_visitas (
        id TEXT PRIMARY KEY, ubicacion TEXT NOT NULL, fecha TEXT NOT NULL, pct_muestreo REAL,
        monitor TEXT, observaciones TEXT, origen TEXT DEFAULT 'app', usuario TEXT, creado_en TEXT)""",
    f"""CREATE TABLE IF NOT EXISTS cit_arboles (
        id TEXT PRIMARY KEY, visita_id TEXT NOT NULL, numero_arbol INTEGER NOT NULL,
        {_cols_conteo}, {_cols_si_no}, observaciones TEXT)""",
    "CREATE INDEX IF NOT EXISTS idx_cit_vis ON cit_visitas (ubicacion, fecha)",
    "CREATE INDEX IF NOT EXISTS idx_cit_arb ON cit_arboles (visita_id)",
]


# ----------------------------------------------------------------------
# Parámetros en cascada
# ----------------------------------------------------------------------
def parametros_finca(con):
    p = {k: v for k, (v, _) in PARAMETROS.items()}
    guardados = leer_sql(con, "SELECT clave, valor FROM cit_parametros")
    for r in guardados.itertuples():
        if r.clave in p and r.valor is not None and not pd.isna(r.valor):
            p[r.clave] = float(r.valor)
    return p


def parametros_lote(con, ubicacion, pct_visita=None):
    """Parámetros vigentes para una visita: visita → lote → finca."""
    p = parametros_finca(con)
    lote = leer_sql(con, "SELECT * FROM cit_lotes WHERE ubicacion = ?", (ubicacion,))
    if not lote.empty:
        for k in ("pct_muestreo", "frutos_por_arbol", "factor_lupa"):
            v = lote[k][0]
            if v is not None and not pd.isna(v):
                p[k] = float(v)
    if pct_visita is not None and not pd.isna(pct_visita):
        p["pct_muestreo"] = float(pct_visita)
    arb = leer_sql(con, "SELECT n_plantas FROM ubicaciones WHERE ubicacion = ?", (ubicacion,))
    p["arboles_lote"] = int(arb["n_plantas"][0]) if not arb.empty and pd.notna(arb["n_plantas"][0]) else 0
    return p


# ----------------------------------------------------------------------
# Cálculo (idéntico a JP_Citrus)
# ----------------------------------------------------------------------
def nivel(valor, alerta, aplicacion):
    if valor >= aplicacion:
        return "ROJO"
    if valor >= alerta:
        return "AMARILLO"
    return "VERDE"


def calcular_visita(arboles, p):
    """arboles: DataFrame con las columnas CONTEOS + SI_NO (una fila por árbol). p: parámetros vigentes."""
    ev = len(arboles)
    a = arboles.copy()
    for c in CONTEOS + SI_NO:
        a[c] = pd.to_numeric(a.get(c, 0), errors="coerce").fillna(0)
    meta = math.ceil(p["arboles_lote"] * p["pct_muestreo"] - 1e-9) if p.get("arboles_lote") else None
    campo = ev * p["frutos_por_arbol"] * p["factor_lupa"]
    ab = a[[f"ab_{t}" for t in TAMANOS]].sum(axis=1) if ev else pd.Series(dtype=float)
    at = a[[f"at_{t}" for t in TAMANOS]].sum(axis=1) if ev else pd.Series(dtype=float)
    sab, sat = float(ab.sum()), float(at.sum())
    pct = (lambda s: float((s > 0).sum()) / ev if ev else 0.0)
    r = {
        "arboles_evaluados": ev, "meta_arboles": meta,
        "cumplimiento": (ev / meta) if meta else None,
        "campo_lupa": campo, "acaros_blancos": sab, "acaros_tostadores": sat,
        "indice_blanco": sab / campo if campo else 0.0,
        "indice_tostador": sat / campo if campo else 0.0,
        "incidencia_blanco": pct(ab), "incidencia_tostador": pct(at),
        "incidencia_acaros": pct(ab + at),
        "mg_hoja": pct(a["mg_hoja"]) if ev else 0.0, "mg_fruto": pct(a["mg_fruto"]) if ev else 0.0,
        "flor": pct(a["flor"]) if ev else 0.0, "afidos": pct(a["afidos"]) if ev else 0.0,
        "diaphorina": pct(a["diaphorina"]) if ev else 0.0, "trips": pct(a["trips"]) if ev else 0.0,
    }
    for t in TAMANOS:   # índices e incidencias por tamaño de fruto (como la hoja SESIONES)
        for x in ("ab", "at"):
            r[f"ind_{x}_{t}"] = float(a[f"{x}_{t}"].sum()) / campo if campo else 0.0
            r[f"inc_{x}_{t}"] = pct(a[f"{x}_{t}"]) if ev else 0.0
    r["umbral"] = r["indice_blanco"] + r["indice_tostador"]
    ncp = int(((a["caida_petalo_limpia"] > 0) | (a["caida_petalo_antracnosis"] > 0)).sum()) if ev else 0
    r["arboles_caida_petalo"] = ncp
    r["antracnosis"] = float((a["caida_petalo_antracnosis"] > 0).sum()) / ncp if ncp else 0.0
    # Semáforos
    r["sem_acaros"] = nivel(r["umbral"], p["acaros_alerta"], p["acaros_aplicacion"]) if ev else "SIN DATOS"
    r["sem_diaphorina"] = nivel(r["diaphorina"], p["diaph_alerta"], p["diaph_aplicacion"]) if ev else "SIN DATOS"
    r["sem_afidos"] = nivel(r["afidos"], p["afidos_alerta"], p["afidos_aplicacion"]) if ev else "SIN DATOS"
    r["sem_trips"] = nivel(r["trips"], p["trips_alerta"], p["trips_aplicacion"]) if ev else "SIN DATOS"
    r["sem_antracnosis"] = nivel(r["antracnosis"], p["antrac_alerta"], p["antrac_aplicacion"]) if ncp else "SIN DATOS"
    return r


def resumen_visitas(con, desde=None, hasta=None, ubicacion=None):
    """Una fila por visita con todos sus índices y semáforos, calculados desde los árboles."""
    filtro, params = [], []
    if desde:
        filtro.append("v.fecha >= ?"); params.append(desde)
    if hasta:
        filtro.append("v.fecha <= ?"); params.append(hasta)
    if ubicacion:
        filtro.append("v.ubicacion = ?"); params.append(ubicacion)
    where = ("WHERE " + " AND ".join(filtro)) if filtro else ""
    vis = leer_sql(con, f"SELECT * FROM cit_visitas v {where} ORDER BY v.fecha, v.ubicacion", params)
    if vis.empty:
        return pd.DataFrame()
    ids = vis["id"].tolist()
    arb = pd.concat([leer_sql(con, f"SELECT * FROM cit_arboles WHERE visita_id IN ({','.join('?' * len(ids[i:i + 400]))})",
                              ids[i:i + 400]) for i in range(0, len(ids), 400)], ignore_index=True)
    filas = []
    cache = {}
    for v in vis.itertuples():
        clave = (v.ubicacion, v.pct_muestreo)
        if clave not in cache:
            cache[clave] = parametros_lote(con, v.ubicacion, v.pct_muestreo)
        r = calcular_visita(arb[arb["visita_id"] == v.id], cache[clave])
        r.update({"visita_id": v.id, "fecha": v.fecha, "ubicacion": v.ubicacion, "monitor": v.monitor,
                  "pct_muestreo": cache[clave]["pct_muestreo"], "observaciones": v.observaciones})
        filas.append(r)
    return pd.DataFrame(filas)


# ----------------------------------------------------------------------
# Guardar una visita (desde la pantalla del PC o desde el celular)
# ----------------------------------------------------------------------
def guardar_visita(con, ubicacion, fecha, arboles, monitor="", observaciones="", pct_muestreo=None,
                   origen="app", usuario="", visita_id=None):
    visita_id = visita_id or uuid.uuid4().hex
    ahora = datetime.now().isoformat(timespec="seconds")
    ejecutar(con, """INSERT OR REPLACE INTO cit_visitas (id, ubicacion, fecha, pct_muestreo, monitor, observaciones,
                     origen, usuario, creado_en) VALUES (?,?,?,?,?,?,?,?,?)""",
             (visita_id, ubicacion, fecha, pct_muestreo, monitor, observaciones, origen, usuario, ahora))
    con.execute("DELETE FROM cit_arboles WHERE visita_id = ?", (visita_id,))
    columnas = ["id", "visita_id", "numero_arbol"] + CONTEOS + SI_NO + ["observaciones"]
    filas = []
    for i, a in enumerate(arboles.to_dict("records"), start=1):
        n = int(a.get("numero_arbol") or i)
        filas.append(tuple([f"{visita_id}-{n}", visita_id, n]
                           + [int(a.get(c) or 0) for c in CONTEOS]
                           + [1 if a.get(c) in (1, True, "1", "Sí", "SI", "X", "x") else 0 for c in SI_NO]
                           + [a.get("observaciones") or None]))
    if filas:
        con.executemany(f"INSERT INTO cit_arboles ({', '.join(columnas)}) VALUES ({', '.join('?' * len(columnas))})", filas)
    con.commit()
    return visita_id


# ----------------------------------------------------------------------
# Importar el histórico de JP_Citrus (hoja CAPTURA del Excel INFORME_TECNICO_CITRICOS)
# ----------------------------------------------------------------------
MAPA_CAPTURA = {v: k for k, v in NOMBRES.items()}


def importar_jp_citrus(con, archivo, finca_jp, usuario=""):
    """
    Lee las hojas PARAMETROS y CAPTURA del Excel de JP_Citrus y guarda las visitas de la finca 'finca_jp'.
    Los lotes deben existir con el MISMO nombre en las ubicaciones de AGRAMORI.
    Se puede correr varias veces: cada visita tiene un código fijo (finca|lote|fecha) y se reemplaza, no se duplica.
    """
    x = pd.ExcelFile(archivo)
    cap = pd.read_excel(x, "CAPTURA")
    cap = cap[cap["Finca"].astype(str).str.strip().str.upper() == finca_jp.strip().upper()]
    if cap.empty:
        raise ValueError(f"No hay capturas de la finca '{finca_jp}' en el archivo.")
    cap["Lote"] = cap["Lote"].astype(str).str.strip().str.upper()
    ubic = set(leer_sql(con, "SELECT ubicacion FROM ubicaciones")["ubicacion"])
    faltan = sorted(set(cap["Lote"]) - ubic)
    if faltan:
        raise ValueError(f"Estos lotes no existen en las ubicaciones de la finca: {faltan}. "
                         "Agrégalos con el mismo nombre en la plantilla y recarga la finca.")

    # Ajustes por lote (% muestreo, frutos por árbol, factor lupa) de la hoja PARAMETROS, sección 3
    try:
        par = pd.read_excel(x, "PARAMETROS", header=None)
        ini = par.index[par[0].astype(str).str.startswith("3.")][0] + 2
        for _, r in par.iloc[ini:].iterrows():
            if str(r[1]).strip().upper() != finca_jp.strip().upper() or pd.isna(r[2]):
                if str(r[0]).startswith("4."):
                    break
                continue
            ejecutar(con, "INSERT OR REPLACE INTO cit_lotes (ubicacion, pct_muestreo, frutos_por_arbol, factor_lupa) "
                          "VALUES (?,?,?,?)",
                     (str(r[2]).strip().upper(), _num(r[4]), _num(r[5]), _num(r[6])))
    except Exception:
        pass  # si la hoja no está, quedan los valores de la finca

    n_vis = n_arb = 0
    for (lote, fecha), g in cap.groupby(["Lote", "Fecha"]):
        f = pd.to_datetime(fecha).date().isoformat()
        arboles = pd.DataFrame({MAPA_CAPTURA[c]: g[c].fillna(0).astype(int).values
                                for c in MAPA_CAPTURA if c in g.columns})
        arboles["numero_arbol"] = g["Árbol"].astype(int).values
        arboles["observaciones"] = g["Observaciones"].where(g["Observaciones"].notna(), None).values \
            if "Observaciones" in g.columns else None
        monitor = str(g["Monitor"].dropna().iloc[0]).upper() if "Monitor" in g.columns and g["Monitor"].notna().any() else ""
        guardar_visita(con, lote, f, arboles, monitor=monitor, origen="historico", usuario=usuario,
                       visita_id=f"JP|{finca_jp.upper()}|{lote}|{f}")
        n_vis += 1
        n_arb += len(arboles)
    return f"Histórico importado: {n_vis} visitas, {n_arb} árboles evaluados."


def _num(v):
    try:
        return None if v is None or pd.isna(v) else float(v)
    except Exception:
        return None

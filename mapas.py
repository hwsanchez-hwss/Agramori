# -*- coding: utf-8 -*-
"""
mapas.py  —  Mapa de lotes y Recorridos GPS de AGRAMORI (por finca).

* Lotes: se cargan desde un KMZ/KML de Google Earth (forma real de cada lote).
* Recorridos: archivos GPX de GPSLogger (uno por celular y día). Para no gastar
  lecturas en Turso, cada recorrido se guarda en UNA fila (puntos comprimidos)
  y aparte el resumen de cuánto tiempo y distancia estuvo en cada lote.
"""
import io
import json
import math
import uuid
import zipfile
import xml.etree.ElementTree as ET

import numpy as np
import pandas as pd

from db import ejecutar, leer_sql

TABLAS_MAPAS = [
    """CREATE TABLE IF NOT EXISTS poligonos (
        ubicacion TEXT NOT NULL, parte INTEGER NOT NULL, orden INTEGER NOT NULL, lon REAL, lat REAL,
        PRIMARY KEY (ubicacion, parte, orden))""",
    """CREATE TABLE IF NOT EXISTS recorridos (
        id TEXT PRIMARY KEY, dispositivo TEXT, fecha TEXT, inicio TEXT, fin TEXT,
        km REAL, puntos INTEGER, trazo TEXT, archivo TEXT, usuario TEXT, creado_en TEXT)""",
    """CREATE TABLE IF NOT EXISTS recorrido_lotes (
        recorrido_id TEXT, ubicacion TEXT, minutos REAL, metros REAL, PRIMARY KEY (recorrido_id, ubicacion))""",
    "CREATE INDEX IF NOT EXISTS idx_rec_fecha ON recorridos (fecha)",
]


# ----------------------------------------------------------------------
# KMZ / KML  →  polígonos
# ----------------------------------------------------------------------
def leer_kmz(archivo):
    """Devuelve un DataFrame (nombre, parte, orden, lon, lat) con cada polígono del KMZ/KML."""
    datos = archivo.read() if hasattr(archivo, "read") else open(archivo, "rb").read()
    if datos[:2] == b"PK":  # KMZ = zip con un .kml adentro
        with zipfile.ZipFile(io.BytesIO(datos)) as z:
            kml = next(n for n in z.namelist() if n.lower().endswith(".kml"))
            datos = z.read(kml)
    raiz = ET.fromstring(datos)
    filas = []
    for pm in raiz.iter():
        if pm.tag.split("}")[-1] != "Placemark":
            continue
        nombre = ""
        for h in pm:
            if h.tag.split("}")[-1] == "name" and h.text:
                nombre = h.text.strip()
        parte = 0
        for el in pm.iter():
            if el.tag.split("}")[-1] != "outerBoundaryIs":
                continue
            coords = next((c.text for c in el.iter() if c.tag.split("}")[-1] == "coordinates" and c.text), None)
            if not coords:
                continue
            parte += 1
            for i, trio in enumerate(coords.split()):
                v = trio.split(",")
                filas.append((nombre, parte, i, float(v[0]), float(v[1])))
    if not filas:
        raise ValueError("No encontré polígonos en el archivo. Exporta los lotes desde Google Earth como KMZ o KML.")
    return pd.DataFrame(filas, columns=["nombre", "parte", "orden", "lon", "lat"])


def guardar_poligonos(con, pol, equivalencias):
    """equivalencias: {nombre en el KMZ: ubicación de AGRAMORI (o '' para no usarlo)}"""
    pol = pol.copy()
    pol["ubicacion"] = pol["nombre"].map(equivalencias).fillna("")
    pol = pol[pol["ubicacion"] != ""]
    # Si dos polígonos del KMZ van al mismo lote, quedan como partes 1, 2, ...
    pol["parte"] = pol.groupby("ubicacion")["nombre"].transform(lambda s: pd.factorize(s)[0]) * 100 + pol["parte"]
    filas = [(r.ubicacion, int(r.parte), int(r.orden), float(r.lon), float(r.lat)) for r in pol.itertuples()]
    con.execute("BEGIN")
    try:
        con.execute("DELETE FROM poligonos")
        con.executemany("INSERT INTO poligonos (ubicacion, parte, orden, lon, lat) VALUES (?,?,?,?,?)", filas)
        con.commit()
    except Exception:
        con.rollback()
        raise
    return f"Mapa guardado: {pol['ubicacion'].nunique()} lotes con su forma."


def cargar_poligonos(con):
    return leer_sql(con, "SELECT ubicacion, parte, orden, lon, lat FROM poligonos ORDER BY ubicacion, parte, orden")


def area_ha(g):
    """Área aproximada de un polígono (lon/lat) en hectáreas."""
    lat0 = math.radians(g["lat"].mean())
    x = np.radians(g["lon"].to_numpy()) * 6371000 * math.cos(lat0)
    y = np.radians(g["lat"].to_numpy()) * 6371000
    return abs(np.dot(x, np.roll(y, 1)) - np.dot(y, np.roll(x, 1))) / 2 / 10000


# ----------------------------------------------------------------------
# GPX  →  recorrido
# ----------------------------------------------------------------------
def leer_gpx(contenido):
    """Puntos (tiempo UTC, lat, lon) de un GPX de GPSLogger u otra app."""
    raiz = ET.fromstring(contenido)
    puntos = []
    for el in raiz.iter():
        if el.tag.split("}")[-1] != "trkpt":
            continue
        t = None
        for h in el:
            if h.tag.split("}")[-1] == "time" and h.text:
                t = pd.to_datetime(h.text, utc=True, errors="coerce")
        if t is None or pd.isna(t):
            continue
        puntos.append((t, float(el.attrib["lat"]), float(el.attrib["lon"])))
    puntos.sort(key=lambda p: p[0])
    return pd.DataFrame(puntos, columns=["t", "lat", "lon"])


def distancia_m(lat1, lon1, lat2, lon2):
    r = 6371000.0
    p1, p2 = np.radians(lat1), np.radians(lat2)
    dp, dl = p2 - p1, np.radians(lon2 - lon1)
    a = np.sin(dp / 2) ** 2 + np.cos(p1) * np.cos(p2) * np.sin(dl / 2) ** 2
    return 2 * r * np.arcsin(np.sqrt(a))


def lotes_de_puntos(lons, lats, poligonos):
    """Lote de cada punto (o None si cae fuera de los lotes). Mismo método de AGROKAHAI."""
    lons, lats = np.asarray(lons, float), np.asarray(lats, float)
    res = np.full(len(lons), None, dtype=object)
    libre = np.ones(len(lons), dtype=bool)
    if poligonos is None or poligonos.empty or len(lons) == 0:
        return res
    for (lote, _p), g in poligonos.groupby(["ubicacion", "parte"]):
        g = g.sort_values("orden")
        xs, ys = g["lon"].to_numpy(float), g["lat"].to_numpy(float)
        cand = np.where(libre & (lons >= xs.min()) & (lons <= xs.max()) & (lats >= ys.min()) & (lats <= ys.max()))[0]
        if len(cand) == 0:
            continue
        px, py = lons[cand], lats[cand]
        dentro = np.zeros(len(cand), dtype=bool)
        j = len(xs) - 1
        for i in range(len(xs)):
            cruza = (ys[i] > py) != (ys[j] > py)
            with np.errstate(divide="ignore", invalid="ignore"):
                xint = (xs[j] - xs[i]) * (py - ys[i]) / (ys[j] - ys[i]) + xs[i]
            dentro ^= cruza & (px < xint)
            j = i
        sel = cand[dentro]
        res[sel] = str(lote)
        libre[sel] = False
    return res


def guardar_recorrido(con, contenido, dispositivo, nombre_archivo, usuario, paso_m=8):
    """Lee un GPX, lo simplifica (un punto cada ~8 m), calcula km y tiempo por lote, y lo guarda."""
    p = leer_gpx(contenido)
    if len(p) < 2:
        raise ValueError(f"{nombre_archivo}: el archivo no trae puntos GPS con hora.")
    p["t_local"] = p["t"].dt.tz_convert("America/Bogota")
    d = distancia_m(p["lat"].shift(), p["lon"].shift(), p["lat"], p["lon"]).fillna(0)
    dt = p["t"].diff().dt.total_seconds().fillna(0)
    d = d.where(dt < 600, 0)                      # saltos de más de 10 min sin señal: no se cuentan
    dt = dt.where(dt < 600, 0)
    pol = cargar_poligonos(con)
    p["lote"] = lotes_de_puntos(p["lon"], p["lat"], pol)
    p["d"], p["dt"] = d, dt
    resumen = (p.dropna(subset=["lote"]).groupby("lote").agg(minutos=("dt", lambda s: s.sum() / 60), metros=("d", "sum"))
               .reset_index())
    # Simplificar el trazo para guardarlo en una sola fila
    keep, acum = [0], 0.0
    for i in range(1, len(p)):
        acum += p["d"].iat[i]
        if acum >= paso_m or i == len(p) - 1:
            keep.append(i)
            acum = 0.0
    s = p.iloc[keep]
    t0 = s["t"].iat[0]
    trazo = json.dumps([[round(r.lon, 6), round(r.lat, 6), int((r.t - t0).total_seconds())] for r in s.itertuples()])
    rid = uuid.uuid4().hex
    fecha = p["t_local"].iat[0].date().isoformat()
    ejecutar(con, """INSERT INTO recorridos (id, dispositivo, fecha, inicio, fin, km, puntos, trazo, archivo, usuario, creado_en)
                     VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
             (rid, dispositivo, fecha, p["t_local"].iat[0].isoformat(timespec="seconds"),
              p["t_local"].iat[-1].isoformat(timespec="seconds"), round(float(d.sum()) / 1000, 2), len(s), trazo,
              nombre_archivo, usuario, pd.Timestamp.now().isoformat(timespec="seconds")))
    for r in resumen.itertuples():
        ejecutar(con, "INSERT INTO recorrido_lotes (recorrido_id, ubicacion, minutos, metros) VALUES (?,?,?,?)",
                 (rid, r.lote, round(float(r.minutos), 1), round(float(r.metros), 0)))
    lotes_txt = ", ".join(f"{r.lote} ({r.minutos:.0f} min)" for r in resumen.itertuples()) or "fuera de los lotes"
    return f"{nombre_archivo}: {fecha}, {float(d.sum()) / 1000:.1f} km — {lotes_txt}"


def trazo_df(trazo_json, inicio):
    pts = json.loads(trazo_json)
    t0 = pd.Timestamp(inicio)
    return pd.DataFrame([(lon, lat, t0 + pd.Timedelta(seconds=s)) for lon, lat, s in pts], columns=["lon", "lat", "t"])

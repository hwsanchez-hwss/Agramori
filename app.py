# -*- coding: utf-8 -*-
"""
AGRAMORI — App multifinca (versión 0.1: inicio de sesión, selector de finca y Captura de Campo)

Para correrla en tu PC (desde la carpeta Aplicacion_Agramori):
    streamlit run app.py
"""
from datetime import date, datetime, time as hora

import importlib
import sys

import pandas as pd
import streamlit as st

# Streamlit Cloud deja en memoria los módulos de la versión anterior cuando se actualiza el código:
# se recargan aquí para que app.py y sus módulos siempre sean de la misma versión.
for _m in ("db", "esquema", "reglas", "cargar_bases", "costos", "citricos", "mapas"):
    if _m in sys.modules:
        importlib.reload(sys.modules[_m])

from db import conectar_desde_secretos, ejecutar, leer_sql, nativo
from esquema import TABLAS_CATALOGO, TABLAS_CONTROL, TABLAS_FINCA, crear_tablas
from cargar_bases import cargar_catalogo, cargar_finca, guardar_usuario
import math

from citricos import (CONTEOS, NOMBRES, OPCIONES_MUESTREO, PARAMETROS, SI_NO, TABLAS_CITRICOS, calcular_visita,
                      guardar_visita, importar_jp_citrus, parametros_finca, parametros_lote, resumen_visitas)
from costos import calcular_costos_mes, comidas_sin_labores, personas_sin_nomina, rango_mes, resumen_alimentacion
from mapas import (TABLAS_MAPAS, area_ha, cargar_poligonos, guardar_poligonos, guardar_recorrido, leer_kmz,
                   trazo_df)
from reglas import actividades_permitidas, clave_correcta, huella_movil, resolver_costeo, sin_tildes

st.set_page_config(page_title="AGRAMORI", page_icon="🌱", layout="wide")

VERDE, ROJO = "#1F3A5F", "#C62828"   # color principal de AGRAMORI: azul profundo (VERDE se deja como nombre)
# Cada vez que se agregan tablas nuevas se sube este número: así cada sesión abierta las crea
# (antes, una sesión abierta antes de la actualización no creaba las tablas nuevas).
VERSION_ESQUEMA = "0.8"
st.markdown(
    f"""<style>
    /* Vista compacta para PC: letra un poco menor, campos más bajos y menos aire entre elementos */
    html, body, [class*="css"] {{font-size: 14px}}
    .block-container {{padding-top: 2.3rem; padding-bottom: 3rem; padding-left: 1.6rem; padding-right: 1.6rem; max-width: 1600px}}
    [data-testid="stVerticalBlock"] {{gap: .38rem}}
    [data-testid="stHorizontalBlock"] {{gap: .6rem}}
    [data-testid="stHeader"] {{height: 2.2rem; background: transparent}}
    [data-testid="stSidebar"] {{min-width: 230px !important; max-width: 250px !important}}
    [data-testid="stSidebarContent"] {{padding-top: .4rem}}
    h1, h2, h3 {{margin: .2rem 0 .1rem !important; padding: 0 !important}}
    h3 {{font-size: 1.15rem !important}}
    h5 {{font-size: .95rem !important; margin: .25rem 0 .35rem !important; padding: 0 !important; line-height: 1.3 !important}}
    [data-testid="stWidgetLabel"] p {{font-size: .8rem !important}}
    [data-testid="stWidgetLabel"] {{min-height: 1.1rem; margin-bottom: .05rem}}
    div[data-baseweb="select"] > div, div[data-baseweb="input"], div[data-baseweb="base-input"] {{min-height: 2.1rem}}
    div[data-baseweb="select"] > div {{padding-top: 0; padding-bottom: 0}}
    input, textarea, div[data-baseweb="select"] span {{font-size: .88rem !important}}
    .stButton button, .stDownloadButton button, [data-testid="stFormSubmitButton"] button {{min-height: 2.1rem; padding: .2rem .9rem}}
    .stTabs [data-baseweb="tab-list"] {{gap: 1rem}}
    .stTabs [data-baseweb="tab"] {{padding: .25rem 0; font-weight: 600; font-size: .9rem}}
    .stTabs [data-baseweb="tab-panel"] {{padding-top: .35rem}}
    [data-testid="stMetric"] {{padding: 0}}
    [data-testid="stMetricLabel"] p {{font-size: .78rem !important}}
    [data-testid="stMetricValue"] {{font-size: 1.25rem}}
    [data-testid="stExpander"] summary {{padding: .35rem .7rem}}
    div[data-testid="stVerticalBlockBorderWrapper"] > div {{padding: .55rem .8rem}}
    [data-testid="stCaptionContainer"] {{font-size: .78rem}}
    .st-key-guardar_dia button, .st-key-agregar_bloque button {{background:{VERDE};color:white;border:0}}
    .st-key-quitar_bloque button {{background:{ROJO};color:white;border:0}}
    </style>""",
    unsafe_allow_html=True,
)


# ======================================================================
# Cabezote: foto de la finca con su nombre (cada finca puede subir la suya en Administración)
# ======================================================================
import base64
from pathlib import Path

CABEZOTE_DEFECTO = Path(__file__).parent / "assets" / "cabezote_defecto.jpg"


@st.cache_data(ttl=600, show_spinner=False)
def foto_cabezote(cod_finca):
    try:
        df = leer_sql(con_finca(cod_finca), "SELECT b64 FROM imagenes WHERE clave = 'cabezote'")
        if not df.empty and df["b64"][0]:
            return df["b64"][0]
    except Exception:
        pass
    return base64.b64encode(CABEZOTE_DEFECTO.read_bytes()).decode() if CABEZOTE_DEFECTO.exists() else ""


def cabezote(cod_finca, nombre):
    cfg = config_finca(cod_finca)
    f = cfg["finca"]
    ub = cfg["ubicaciones"]
    lotes = ub[ub["area"] == "LOTE"]
    plantas = int(pd.to_numeric(lotes["n_plantas"], errors="coerce").fillna(0).sum())
    ha = pd.to_numeric(lotes["area_ha"], errors="coerce").fillna(0).sum()
    cultivos = ", ".join(sorted({c.strip().title() for x in lotes["cultivo"].fillna("") for c in x.split("+") if c.strip()}))
    municipio = f["municipio"][0] if not f.empty and f["municipio"][0] else ""
    datos = " · ".join(x for x in [municipio, cultivos, f"{len(lotes)} lotes" if len(lotes) else "",
                                    f"{ha:,.1f} ha".replace(",", "X").replace(".", ",").replace("X", ".") if ha else "",
                                    f"{plantas:,} plantas".replace(",", ".") if plantas else ""] if x)
    foto = foto_cabezote(cod_finca)
    fondo = (f"linear-gradient(95deg,rgba(14,30,52,.92) 0%,rgba(31,58,95,.68) 38%,rgba(31,58,95,.08) 75%),"
             f"url(data:image/jpeg;base64,{foto}) center 45%/cover") if foto else "linear-gradient(95deg,#12263F,#2C5282)"
    st.markdown(
        f"<div style='border-radius:14px;overflow:hidden;margin:0 0 .4rem;background:{fondo};"
        f"box-shadow:0 3px 14px rgba(0,0,0,.15)'>"
        f"<div style='padding:.55rem 1.4rem;min-height:70px;display:flex;flex-direction:column;justify-content:center'>"
        f"<div style='color:#E8C766;font-size:.66rem;letter-spacing:.24em;font-weight:700'>🌱 AGRAMORI · GESTIÓN DE FINCAS</div>"
        f"<div style='color:#fff;font-size:1.35rem;font-weight:800;line-height:1.15;margin:.15rem 0;"
        f"text-shadow:0 2px 6px rgba(0,0,0,.45)'>{nombre}</div>"
        f"<div style='color:#DCE6F2;font-size:.8rem'>{datos}</div></div>"
        f"<div style='height:4px;background:linear-gradient(90deg,#C8941B,#E8C766,#C8941B)'></div></div>",
        unsafe_allow_html=True)


# ======================================================================
# Conexiones
# ======================================================================
def con_control():
    con = conectar_desde_secretos(st.secrets, "control")
    if f"control_ok_{VERSION_ESQUEMA}" not in st.session_state:
        crear_tablas(con, TABLAS_CONTROL)
        st.session_state[f"control_ok_{VERSION_ESQUEMA}"] = True
    return con


def con_catalogo():
    con = conectar_desde_secretos(st.secrets, "catalogo")
    if f"catalogo_ok_{VERSION_ESQUEMA}" not in st.session_state:
        crear_tablas(con, TABLAS_CATALOGO)
        st.session_state[f"catalogo_ok_{VERSION_ESQUEMA}"] = True
    return con


def con_finca(cod_finca):
    con = conectar_desde_secretos(st.secrets, "fincas", cod_finca)
    marca = f"finca_ok_{cod_finca}_{VERSION_ESQUEMA}"
    if marca not in st.session_state:  # agrega tablas nuevas si la base es de una versión anterior
        crear_tablas(con, TABLAS_FINCA + TABLAS_CITRICOS + TABLAS_MAPAS)
        st.session_state[marca] = True
    return con


@st.cache_data(ttl=600, show_spinner=False)
def catalogo():
    """El catálogo cambia poco: se lee como máximo cada 10 minutos."""
    con = con_catalogo()
    return {
        "actividades": leer_sql(con, "SELECT * FROM actividades"),
        "matriz": leer_sql(con, "SELECT * FROM matriz"),
        "areas": leer_sql(con, "SELECT * FROM areas"),
        "objetivos": leer_sql(con, "SELECT cod, nombre_comun, cultivos FROM objetivos_fito"),
        "unidades": leer_sql(con, "SELECT cod, unidad FROM unidades"),
    }


@st.cache_data(ttl=300, show_spinner=False)
def config_finca(cod_finca):
    con = con_finca(cod_finca)
    return {
        "finca": leer_sql(con, "SELECT * FROM finca"),
        "activas": set(leer_sql(con, "SELECT cod FROM actividades_finca WHERE usar = 'Sí'")["cod"].astype(int)),
        "ubicaciones": leer_sql(con, "SELECT * FROM ubicaciones WHERE activa = 'Sí' ORDER BY area, ubicacion"),
        "equipos": leer_sql(con, "SELECT equipo FROM equipos WHERE activo = 1 ORDER BY equipo")["equipo"].tolist(),
    }


# ======================================================================
# Inicio de sesión
# ======================================================================
def pantalla_primer_admin():
    st.markdown(f"<h1 style='color:{VERDE}'>🌱 AGRAMORI</h1>", unsafe_allow_html=True)
    st.info("Primera vez: crea el usuario ADMINISTRADOR. Este paso solo aparece mientras no haya ningún usuario.")
    with st.form("primer_admin"):
        usuario = st.text_input("Usuario")
        nombre = st.text_input("Nombre")
        clave = st.text_input("Clave (mín. 6)", type="password")
        clave2 = st.text_input("Repite la clave", type="password")
        if st.form_submit_button("Crear administrador"):
            if clave != clave2:
                st.error("Las claves no coinciden.")
            else:
                try:
                    guardar_usuario(st.secrets, usuario, nombre, "ADMIN", [], clave)
                    st.success("Listo. Ahora entra con tu usuario y clave.")
                    st.rerun()
                except Exception as e:
                    st.error(str(e))


FOTO_INGRESO = Path(__file__).parent / "assets" / "ingreso.jpg"


@st.cache_data(show_spinner=False)
def foto_ingreso():
    return base64.b64encode(FOTO_INGRESO.read_bytes()).decode() if FOTO_INGRESO.exists() else ""


def pantalla_login():
    if leer_sql(con_control(), "SELECT COUNT(*) AS n FROM usuarios")["n"][0] == 0:
        pantalla_primer_admin()
        return
    foto = foto_ingreso()
    st.markdown(f"""<style>
      [data-testid="stApp"] {{background: linear-gradient(90deg, rgba(10,22,40,.55) 0%, rgba(10,22,40,.15) 45%,
                              rgba(10,22,40,.35) 100%), url(data:image/jpeg;base64,{foto}) center 40%/cover fixed}}
      [data-testid="stHeader"] {{background: transparent}}
      .block-container {{max-width: 1250px; padding-top: 14vh}}
      [data-testid="stForm"] {{border: 0; padding: 0}}
      .st-key-login_caja {{background: rgba(255,255,255,.16); backdrop-filter: blur(14px) saturate(140%);
                          -webkit-backdrop-filter: blur(14px) saturate(140%); border: 1px solid rgba(255,255,255,.38);
                          border-radius: 18px; padding: 2rem 2rem 1.5rem; box-shadow: 0 12px 40px rgba(0,0,0,.25)}}
      .st-key-login_caja [data-testid="stWidgetLabel"] p {{color: #fff !important; font-weight: 600}}
      .st-key-login_caja div[data-baseweb="input"], .st-key-login_caja div[data-baseweb="base-input"] {{
                          background: rgba(255,255,255,.82) !important; border-radius: 10px}}
      .st-key-login_caja [data-testid="stFormSubmitButton"] button {{background: #1F3A5F; color: #fff; border: 0;
                          min-height: 2.6rem; font-weight: 700; letter-spacing: .06em}}
      .st-key-login_caja [data-testid="stFormSubmitButton"] button:hover {{background: #C8941B; color: #fff}}
    </style>""", unsafe_allow_html=True)
    izq, der = st.columns([1.5, 1], gap="large", vertical_alignment="bottom")
    izq.markdown(
        "<div style='padding:0 0 1.2rem .4rem;text-shadow:0 2px 10px rgba(0,0,0,.55)'>"
        "<div style='color:#E8C766;font-size:.75rem;letter-spacing:.3em;font-weight:700'>GESTIÓN DE FINCAS</div>"
        "<div style='color:#fff;font-size:2.3rem;font-weight:800;line-height:1.15;margin:.35rem 0 .5rem'>"
        "Cada labor, cada lote,<br>cada peso en un solo lugar.</div>"
        "<div style='color:#EEF3F9;font-size:.95rem'>Labores · Costos · Inventario · Monitoreo de plagas · Mapas</div></div>",
        unsafe_allow_html=True)
    with der.container(key="login_caja"):
        st.markdown("<div style='font-size:2rem;font-weight:800;color:#fff;line-height:1.1;"
                    "text-shadow:0 2px 8px rgba(0,0,0,.35)'>🌱 AGRAMORI</div>"
                    "<div style='color:#EEF3F9;font-size:.88rem;margin:.25rem 0 1.2rem'>Ingresa con tu usuario y clave</div>",
                    unsafe_allow_html=True)
        with st.form("login"):
            usuario = st.text_input("Usuario", placeholder="tu usuario").strip().lower()
            clave = st.text_input("Clave", type="password", placeholder="••••••")
            entrar = st.form_submit_button("ENTRAR", width="stretch")
        aviso_login = st.empty()
        st.markdown("<div style='color:#E3E9F1;font-size:.72rem;margin-top:.8rem;text-align:center'>"
                    "Cada finca ve solo su información · ¿Olvidaste la clave? Pídela a tu administrador</div>",
                    unsafe_allow_html=True)
    if entrar:
        df = leer_sql(con_control(), "SELECT * FROM usuarios WHERE usuario = ? AND activo = 1", (usuario,))
        if df.empty or not clave_correcta(clave, df["sal"][0], df["clave_hash"][0]):
            aviso_login.error("Usuario o clave incorrectos.")
            return
        # Primera vez después de la app de campo: guarda la huella que entiende el servidor del celular
        if "clave_movil" not in df.columns or not df["clave_movil"][0]:
            try:
                ejecutar(con_control(), "UPDATE usuarios SET clave_movil = ? WHERE usuario = ?", (huella_movil(clave), usuario))
            except Exception:
                pass
        st.session_state["usuario"] = usuario
        st.session_state["nombre"] = df["nombre"][0]
        st.session_state["rol"] = df["rol"][0]
        st.rerun()


def fincas_del_usuario():
    con = con_control()
    if st.session_state["rol"] == "ADMIN":
        return leer_sql(con, "SELECT cod_finca, nombre FROM fincas WHERE activa = 1 ORDER BY cod_finca")
    return leer_sql(con, """SELECT f.cod_finca, f.nombre FROM fincas f
                            JOIN usuario_finca u ON u.cod_finca = f.cod_finca
                            WHERE u.usuario = ? AND f.activa = 1 ORDER BY f.cod_finca""",
                    (st.session_state["usuario"],))


# ======================================================================
# Pantalla: Inicio
# ======================================================================
def pantalla_inicio(cod_finca):
    cfg = config_finca(cod_finca)
    con = con_finca(cod_finca)
    hoy = date.today()
    mes_ini = hoy.replace(day=1).isoformat()
    reg_mes = leer_sql(con, "SELECT COUNT(*) AS n, COALESCE(SUM(horas),0) AS h FROM registros WHERE fecha >= ?", (mes_ini,))
    personas = leer_sql(con, "SELECT COUNT(*) AS n FROM personal WHERE activo = 1")["n"][0]
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Ubicaciones activas", len(cfg["ubicaciones"]))
    c2.metric("Actividades en uso", len(cfg["activas"]))
    c3.metric("Personas activas", int(personas))
    c4.metric("Horas registradas este mes", f"{reg_mes['h'][0]:,.1f}".replace(",", "."))
    st.subheader("Ubicaciones")
    st.dataframe(cfg["ubicaciones"][["ubicacion", "area", "cultivo", "alias", "area_ha", "n_plantas"]],
                 hide_index=True, width="stretch")


# ======================================================================
# Pantalla: Captura de Campo
#   Fecha + persona una sola vez → alimentación del día → varias actividades → guardar el día.
#   (Mismo flujo de AGROKAHAI: una persona puede hacer varias labores en un día.)
# ======================================================================
CSS_CAPTURA = """<style>
.cap-titulo{font-size:.78rem;font-weight:700;letter-spacing:.06em;color:#1F3A5F;text-transform:uppercase;margin:0 0 .2rem}
.cap-resumen{display:flex;gap:.5rem;flex-wrap:wrap;margin:.1rem 0 .3rem}
.cap-dato{background:#EEF3F9;border:1px solid #C3D3E6;border-radius:8px;padding:.25rem .7rem;font-size:.85rem}
.cap-dato b{color:#1F3A5F}
.cap-aviso{background:#FFF8E1;border:1px solid #FFE082;border-radius:8px;padding:.25rem .7rem;font-size:.85rem}
div[data-testid="stVerticalBlockBorderWrapper"]{padding-top:.2rem}
</style>"""


def k(nombre):
    """Claves 'dinámicas': al sumar el contador, Streamlit dibuja los campos en blanco."""
    return f"{nombre}_{st.session_state.get('v_bloque', 0)}"


def _hora(txt, defecto):
    try:
        h, m = str(txt).split(":")[:2]
        return hora(int(h), int(m))
    except Exception:
        return defecto


def pantalla_captura(cod_finca):
    st.markdown(CSS_CAPTURA, unsafe_allow_html=True)
    cat, cfg = catalogo(), config_finca(cod_finca)
    con = con_finca(cod_finca)
    personal = leer_sql(con, "SELECT persona_id, nombre FROM personal WHERE activo = 1 ORDER BY nombre")
    if personal.empty:
        st.warning("Esta finca no tiene personal. Agrégalo en la pestaña Personal.")
        return
    if cfg["ubicaciones"].empty:
        st.warning("Esta finca no tiene ubicaciones cargadas.")
        return
    st.session_state.setdefault("bloques", [])
    bloques = st.session_state["bloques"]

    # ---------------- 1. Día y persona  +  2. Agregar actividad (una sola caja para ahorrar espacio) ----------------
    caja = st.container(border=True)
    with caja:
        st.markdown("<div class='cap-titulo'>1 · Día y persona</div>", unsafe_allow_html=True)
        c1, c2, c3 = st.columns([1, 2.2, 1.6])
        fecha = c1.date_input("Fecha", value=date.today(), format="DD/MM/YYYY", key="cap_fecha")
        v_p = st.session_state.get("v_persona", 0)
        persona = c2.selectbox("Persona", personal["nombre"], index=None, placeholder="Escribe para buscar…",
                               key=f"cap_persona_{v_p}")
        pid = int(personal.loc[personal["nombre"] == persona, "persona_id"].iloc[0]) if persona else None
        ya = leer_sql(con, "SELECT COALESCE(SUM(horas),0) AS h, COUNT(*) AS n FROM registros WHERE fecha = ? AND persona_id = ?",
                      (fecha.isoformat(), pid)) if pid else None
        com_prev = leer_sql(con, "SELECT comidas FROM alimentacion_dia WHERE fecha = ? AND persona_id = ?",
                            (fecha.isoformat(), pid)) if pid else pd.DataFrame()
        comidas = c3.segmented_control("Comidas en la finca", [0, 1, 2, 3], default=int(com_prev["comidas"][0]) if not com_prev.empty else 3,
                                       key=f"cap_comidas_{v_p}_{pid}", help="Cuántas comidas recibió hoy en el casino (desayuno, almuerzo, cena).")
        if ya is not None and int(ya["n"][0]) > 0:
            st.markdown(f"<div class='cap-aviso'>⚠️ {persona} ya tiene <b>{int(ya['n'][0])} actividades</b> guardadas este día "
                        f"(<b>{ya['h'][0]:.2f} h</b>). Lo que agregues se suma.</div>", unsafe_allow_html=True)

    # ---------------- 2. Agregar actividad ----------------
    ubic = cfg["ubicaciones"]
    etiquetas_ubic = {r.ubicacion: f"{r.ubicacion} · {r.area}" + (f" · {r.cultivo}" if r.cultivo else "") for r in ubic.itertuples()}
    ult_salida = bloques[-1]["hora_salida"] if bloques else None
    with caja:
        st.markdown("<div class='cap-titulo' style='margin-top:.3rem;border-top:1px dashed #DDE4EE;padding-top:.45rem'>"
                    "2 · Agregar actividad</div>", unsafe_allow_html=True)
        a1, a2, a3, a4 = st.columns([1.5, 2.6, .9, .9])
        u_sel = a1.selectbox("Ubicación", list(etiquetas_ubic), format_func=etiquetas_ubic.get, index=None,
                             placeholder="Lote o instalación", key=k("ubic"))
        h_ent = a3.time_input("Entrada", value=_hora(ult_salida, hora(7, 0)), step=900, key=k("hent"))
        h_sal = a4.time_input("Salida", value=hora(15, 0) if not ult_salida else _hora(ult_salida, hora(7, 0)).replace(
            hour=min(_hora(ult_salida, hora(7, 0)).hour + 2, 23)), step=900, key=k("hsal"))
        act, ceco, rubro, descripcion, cod, fila_u = None, None, None, None, None, None
        if u_sel is None:
            a2.selectbox("Actividad", [], placeholder="Primero la ubicación", key=k("act_vacia"))
        else:
            fila_u = ubic[ubic["ubicacion"] == u_sel].iloc[0]
            permitidas = actividades_permitidas(cat["actividades"], cat["matriz"], cfg["activas"], fila_u)
            opciones = {int(r.cod): f"{int(r.cod)}-{r.actividad}" for r in permitidas.itertuples()}
            cod = a2.selectbox("Actividad", list(opciones), format_func=opciones.get, index=None,
                               placeholder="Número o nombre", key=k("act"))
            if cod is not None:
                act = permitidas[permitidas["cod"] == cod].iloc[0]
                area_fila = cat["areas"][cat["areas"]["area"] == fila_u["area"]].iloc[0]
                ceco, rubro, descripcion = resolver_costeo(act["rubro"], area_fila)

        b1, b2, b3, b4, b5, b6 = st.columns([1, 1.3, 1.8, .9, .8, 1.6])
        unidad_act = (act["unidad"] if act is not None and act["unidad"] else "unidad")
        cantidad = b1.number_input(f"Cantidad ({unidad_act})", min_value=0.0, step=1.0, key=k("cant"))
        equipo = b2.selectbox("Equipo", [""] + cfg["equipos"], key=k("eq"), format_func=lambda x: x or "—")
        productos = leer_sql(con, "SELECT producto, unidad FROM productos ORDER BY producto")
        lista_p = [""] + productos["producto"].tolist()
        producto = b3.selectbox("Producto consumido", lista_p, key=k("prod"), format_func=lambda x: x or "—",
                                help="Sale de la lista de Compras. Si no está, regístralo primero en Compras.")
        u_prod = productos.loc[productos["producto"] == producto, "unidad"].iloc[0] if producto else ""
        cant_prod = b4.number_input(f"Cant. {u_prod}".strip(), min_value=0.0, step=0.1, key=k("cprod"), disabled=not producto)
        objetivo = ""
        if act is not None and act["tipo_registro"] in ("APLICACIÓN", "MONITOREO"):
            cult_u = set(str(fila_u["cultivo_cod"] or "").split(",")) - {""}
            obj = cat["objetivos"]
            if cult_u:
                obj = obj[obj["cultivos"].apply(lambda c: c == "TODOS" or bool(cult_u & set(c.split(","))))]
            objetivo = b5.selectbox("Objetivo", [""] + obj["nombre_comun"].tolist(), key=k("obj"),
                                    format_func=lambda x: x or "—") or ""
        else:
            b5.selectbox("Objetivo", ["—"], disabled=True, key=k("obj_no"))
        observacion = b6.text_input("Observación", key=k("obs"))
        # Última fila: 2º equipo (opcional) + resumen de costeo + botón Agregar, todo en una sola línea
        equipo2, producto2, u_prod2, cant_prod2 = "", "", "", 0.0
        dos = bool(st.session_state.get(k("dos_eq")))
        if dos:
            e1, e2, e3, e4, e5 = st.columns([1, 1.3, 1.8, .9, 2.4], vertical_alignment="bottom")
        else:
            e1, e5 = st.columns([1, 6.4], vertical_alignment="center")
        e1.toggle("2º equipo", key=k("dos_eq"), help="Actívalo si trabajaron dos equipos en esta labor "
                                                     "(ej. tractor con ACPM + estacionaria con gasolina).")
        if dos:
            equipo2 = e2.selectbox("Equipo 2", [""] + [e for e in cfg["equipos"] if e != equipo], key=k("eq2"),
                                   format_func=lambda x: x or "—")
            producto2 = e3.selectbox("Producto del equipo 2", lista_p, key=k("prod2"), format_func=lambda x: x or "—")
            u_prod2 = productos.loc[productos["producto"] == producto2, "unidad"].iloc[0] if producto2 else ""
            cant_prod2 = e4.number_input(f"Cant. {u_prod2}".strip(), min_value=0.0, step=0.1, key=k("cprod2"),
                                         disabled=not producto2)
        horas = (datetime.combine(fecha, h_sal) - datetime.combine(fecha, h_ent)).total_seconds() / 3600
        if dos:
            d1, d2 = None, e5
        else:
            d1, d2 = e5.columns([4.6, 1.8], vertical_alignment="center")
        resumen = ""
        if act is not None:
            resumen = (f"<div class='cap-resumen' style='margin:0'><span class='cap-dato'>Se costea en <b>{ceco} → {rubro} → {u_sel}</b></span>"
                       f"<span class='cap-dato'>{act['tipo_registro']}</span>"
                       f"<span class='cap-dato'><b>{max(horas, 0):.2f} h</b></span>"
                       + (f"<span class='cap-dato'>Registrar: {act['dato_extra']}</span>" if act["dato_extra"] else "")
                       + "</div>")
        if resumen:
            (d1 if d1 is not None else st).markdown(resumen, unsafe_allow_html=True)
        if d2.button("➕ Agregar actividad", key="agregar_bloque", width="stretch", disabled=act is None):
            choque = [b for b in bloques if not (h_sal.strftime("%H:%M") <= b["hora_entrada"] or h_ent.strftime("%H:%M") >= b["hora_salida"])]
            if horas <= 0:
                st.error("La hora de salida debe ser mayor que la de entrada.")
            elif choque:
                st.error(f"Ese horario se cruza con {choque[0]['cod']}-{choque[0]['actividad']} "
                         f"({choque[0]['hora_entrada']}–{choque[0]['hora_salida']}).")
            elif producto and not cant_prod:
                st.error("Escribe la cantidad del producto consumido.")
            elif producto2 and not cant_prod2:
                st.error("Escribe la cantidad del producto que gastó el equipo 2.")
            elif producto2 and not equipo2:
                st.error("Escoge cuál fue el equipo 2.")
            else:
                bloques.append({
                    "cod": int(cod), "actividad": act["actividad"], "ubicacion": u_sel, "area": fila_u["area"],
                    "ceco": ceco, "rubro": rubro, "descripcion": descripcion,
                    "hora_entrada": h_ent.strftime("%H:%M"), "hora_salida": h_sal.strftime("%H:%M"),
                    "horas": round(horas, 2), "equipo_1": equipo or None, "cantidad": cantidad or None,
                    "unidad": act["unidad"], "producto": producto or None, "cant_producto": cant_prod or None,
                    "unidad_producto": u_prod or None, "objetivo": objetivo or None, "observacion": observacion,
                    "equipo_2": equipo2 or None, "producto_2": producto2 or None, "cant_producto_2": cant_prod2 or None,
                    "unidad_producto_2": u_prod2 or None,
                })
                bloques.sort(key=lambda b: b["hora_entrada"])
                st.session_state["v_bloque"] = st.session_state.get("v_bloque", 0) + 1
                st.rerun()

    # ---------------- 3. Actividades del día ----------------
    with st.container(border=True):
        total = sum(b["horas"] for b in bloques)
        st.markdown(f"<div class='cap-titulo'>3 · Actividades del día"
                    + (f" — {persona}" if persona else "") + "</div>", unsafe_allow_html=True)
        if bloques:
            vista = pd.DataFrame(bloques)
            vista["Horario"] = vista["hora_entrada"] + "–" + vista["hora_salida"]
            vista["Actividad"] = vista["cod"].astype(str) + "-" + vista["actividad"]
            def _prod(r, n=""):
                p = r.get(f"producto{n}")
                return f"{p} {r[f'cant_producto{n}']:g} {r[f'unidad_producto{n}'] or ''}".strip() if p else ""
            vista["Producto"] = vista.apply(lambda r: " · ".join(x for x in (_prod(r), _prod(r, "_2")) if x), axis=1)
            vista["equipo_1"] = vista.apply(lambda r: " + ".join(x for x in (r.get("equipo_1"), r.get("equipo_2")) if x), axis=1)
            vista["Quitar"] = False
            for c in ("cantidad", "equipo_1", "objetivo"):
                vista[c] = vista[c].apply(lambda x: "" if x is None or (isinstance(x, float) and pd.isna(x)) else
                                          (f"{x:g}" if isinstance(x, (int, float)) else str(x)))
            tabla = st.data_editor(
                vista[["Horario", "ubicacion", "Actividad", "horas", "cantidad", "equipo_1", "Producto", "objetivo", "ceco",
                       "rubro", "Quitar"]],
                hide_index=True, width="stretch", disabled=[c for c in vista.columns if c != "Quitar"],
                column_config={"ubicacion": "Ubicación", "horas": st.column_config.NumberColumn("Horas", format="%.2f"),
                               "cantidad": "Cantidad", "equipo_1": "Equipo", "objetivo": "Objetivo", "ceco": "CECO",
                               "rubro": "Rubro", "Quitar": st.column_config.CheckboxColumn("Quitar", width="small")},
                key=f"tabla_bloques_{st.session_state.get('v_bloque', 0)}")
            if tabla["Quitar"].any():
                st.session_state["bloques"] = [b for b, q in zip(bloques, tabla["Quitar"]) if not q]
                st.session_state["v_bloque"] = st.session_state.get("v_bloque", 0) + 1
                st.rerun()
        g1, g2, g3 = st.columns([1.6, 1.2, 1.2], vertical_alignment="center")
        g1.markdown(f"<div class='cap-resumen' style='margin:0'>"
                    + ("" if bloques else "<span style='font-size:.78rem;color:#6B7685;align-self:center'>Aún sin actividades ·</span>")
                    + f"<span class='cap-dato'>Total del día: <b>{total:.2f} h</b></span>"
                    f"<span class='cap-dato'>Comidas: <b>{comidas if comidas is not None else 0}</b></span></div>",
                    unsafe_allow_html=True)
        if total > 12:
            g2.markdown("<div class='cap-aviso'>Más de 12 horas en el día: revisa los horarios.</div>", unsafe_allow_html=True)
        if g3.button("💾 Guardar día completo", key="guardar_dia", width="stretch", disabled=not bloques and not persona):
            if persona is None:
                st.error("Escoge la persona antes de guardar.")
            elif not bloques and comidas is None:
                st.error("No hay nada que guardar.")
            else:
                ahora = datetime.now().isoformat(timespec="seconds")
                for b in bloques:
                    ejecutar(con, """INSERT INTO registros (fecha, persona_id, cod, actividad, ubicacion, area, ceco, rubro,
                                     descripcion, hora_entrada, hora_salida, horas, equipo_1, cantidad, unidad, producto,
                                     cant_producto, unidad_producto, objetivo, observacion, origen, usuario, creado_en,
                                     equipo_2, producto_2, cant_producto_2, unidad_producto_2)
                                     VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,'PC',?,?,?,?,?,?)""",
                             [nativo(v) for v in (fecha.isoformat(), pid, b["cod"], b["actividad"], b["ubicacion"],
                              b["area"], b["ceco"], b["rubro"], b["descripcion"], b["hora_entrada"], b["hora_salida"],
                              b["horas"], b["equipo_1"], b["cantidad"], b["unidad"], b["producto"], b["cant_producto"],
                              b["unidad_producto"], b["objetivo"], b["observacion"], st.session_state["usuario"], ahora,
                              b.get("equipo_2"), b.get("producto_2"), b.get("cant_producto_2"), b.get("unidad_producto_2"))])
                ejecutar(con, "INSERT OR REPLACE INTO alimentacion_dia (fecha, persona_id, comidas) VALUES (?,?,?)",
                         (fecha.isoformat(), pid, int(comidas or 0)))
                st.session_state["bloques"] = []
                st.session_state["v_persona"] = st.session_state.get("v_persona", 0) + 1  # deja la fecha, limpia la persona
                st.session_state["v_bloque"] = st.session_state.get("v_bloque", 0) + 1
                st.session_state["aviso"] = f"✅ Guardado: {len(bloques)} actividades ({total:.2f} h) y {comidas or 0} comidas de {persona}."
                st.rerun()

    # ---------------- Registros guardados del día ----------------
    with st.expander(f"Registros guardados el {fecha:%d/%m/%Y}", expanded=False):
        del_dia = leer_sql(con, """SELECT r.registro_id, p.nombre AS persona, r.hora_entrada || '–' || r.hora_salida AS horario,
                                          r.ubicacion, r.cod || '-' || r.actividad AS actividad, r.horas, r.cantidad,
                                          TRIM(COALESCE(r.equipo_1, '') || CASE WHEN r.equipo_2 IS NOT NULL
                                               THEN ' + ' || r.equipo_2 ELSE '' END) AS equipos,
                                          r.producto, r.cant_producto, r.producto_2, r.cant_producto_2,
                                          r.objetivo, r.ceco, r.rubro
                                   FROM registros r JOIN personal p ON p.persona_id = r.persona_id
                                   WHERE r.fecha = ? ORDER BY p.nombre, r.hora_entrada""", (fecha.isoformat(),))
        if del_dia.empty:
            st.caption("Todavía no hay registros para esta fecha.")
        else:
            com = leer_sql(con, "SELECT p.nombre AS persona, a.comidas FROM alimentacion_dia a JOIN personal p ON p.persona_id = a.persona_id "
                                "WHERE a.fecha = ?", (fecha.isoformat(),))
            r1, r2, r3 = st.columns(3)
            r1.metric("Personas", del_dia["persona"].nunique())
            r2.metric("Horas", f"{del_dia['horas'].sum():.1f}")
            r3.metric("Comidas", int(com["comidas"].sum()) if not com.empty else 0)
            st.dataframe(del_dia.drop(columns="registro_id"), hide_index=True, width="stretch")
            if st.session_state["rol"] in ("ADMIN", "ASESOR"):
                etq = {r.registro_id: f"{r.persona} · {r.horario} · {r.actividad} · {r.ubicacion}" for r in del_dia.itertuples()}
                borrar = st.selectbox("Eliminar un registro equivocado", list(etq), format_func=etq.get, index=None, key="cap_del")
                if borrar and st.checkbox("Confirmo que quiero eliminarlo", key="cap_del_ok") and st.button("Eliminar", key="cap_del_btn"):
                    ejecutar(con, "DELETE FROM registros WHERE registro_id = ?", (int(borrar),))
                    st.session_state["aviso"] = "Registro eliminado."
                    st.rerun()


# ======================================================================
# Pantalla: Personal
# ======================================================================
def pantalla_personal(cod_finca):
    con = con_finca(cod_finca)
    with st.form("nueva_persona", clear_on_submit=True):
        st.markdown("##### Agregar persona")
        c1, c2, c3, c4 = st.columns(4)
        nombre = c1.text_input("Nombre completo")
        cedula = c2.text_input("Cédula")
        cargo = c3.text_input("Cargo")
        ingreso = c4.date_input("Fecha de ingreso", value=date.today(), format="DD/MM/YYYY")
        if st.form_submit_button("Agregar"):
            nombre = " ".join(nombre.split()).upper()  # siempre en MAYÚSCULAS
            if not nombre:
                st.error("Falta el nombre.")
            elif not leer_sql(con, "SELECT 1 FROM personal WHERE nombre = ? OR (cedula = ? AND cedula <> '')",
                              (nombre, cedula.strip())).empty:
                st.error("Ya existe una persona con ese nombre o cédula.")
            else:
                ejecutar(con, "INSERT INTO personal (nombre, cedula, cargo, fecha_ingreso, activo) VALUES (?,?,?,?,1)",
                         (nombre, cedula.strip(), cargo.strip().upper(), ingreso.isoformat()))
                st.success(f"{nombre} agregado.")
    st.dataframe(leer_sql(con, "SELECT nombre, cedula, cargo, fecha_ingreso, activo FROM personal ORDER BY nombre"),
                 hide_index=True, width="stretch")
    st.divider()
    bloque_equipos(con)


# ======================================================================
# Pantalla: Equipos (dentro de Personal)
# ======================================================================
def bloque_equipos(con):
    st.markdown("##### Equipos y maquinaria")
    with st.form("nuevo_equipo", clear_on_submit=True):
        c1, c2, c3 = st.columns(3)
        equipo = c1.text_input("Equipo (ej. GUADAÑA 1, TRACTOR)")
        tipo = c2.text_input("Tipo")
        combustible = c3.selectbox("Combustible", ["", "GASOLINA", "ACPM", "MEZCLA", "ELÉCTRICO"])
        if st.form_submit_button("Agregar equipo"):
            equipo = " ".join(equipo.split()).upper()
            if equipo:
                ejecutar(con, "INSERT OR REPLACE INTO equipos (equipo, tipo, combustible, activo) VALUES (?,?,?,1)",
                         (equipo, tipo.strip().upper(), combustible))
                config_finca.clear()
                st.success(f"{equipo} agregado.")
    st.dataframe(leer_sql(con, "SELECT equipo, tipo, combustible, activo FROM equipos ORDER BY equipo"),
                 hide_index=True, width="stretch")


# ======================================================================
# Pantalla: Nómina y Alimentación
# ======================================================================
def selector_mes(clave):
    hoy = date.today()
    c1, c2 = st.columns(2)
    anio = c1.selectbox("Año", list(range(hoy.year, hoy.year - 4, -1)), key=f"{clave}_anio")
    mes = c2.selectbox("Mes", list(range(1, 13)), index=hoy.month - 1, key=f"{clave}_mes",
                       format_func=lambda m: MESES[m - 1])
    return int(anio), int(mes)


MESES = ["Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio", "Agosto",
         "Septiembre", "Octubre", "Noviembre", "Diciembre"]


def pantalla_nomina(cod_finca):
    con = con_finca(cod_finca)
    anio, mes = selector_mes("nom")
    personal = leer_sql(con, "SELECT persona_id, nombre, cedula FROM personal WHERE activo = 1 ORDER BY nombre")
    if personal.empty:
        st.info("Primero agrega el personal de la finca.")
        return
    st.markdown("##### Nómina del mes (valor total pagado a cada persona)")
    actual = leer_sql(con, "SELECT persona_id, valor_nomina FROM nomina_mes WHERE anio = ? AND mes = ?", (anio, mes))
    tabla = personal.merge(actual, on="persona_id", how="left")
    tabla["valor_nomina"] = pd.to_numeric(tabla["valor_nomina"], errors="coerce").fillna(0.0)
    editada = st.data_editor(
        tabla, hide_index=True, width="stretch", key=f"ed_nom_{anio}_{mes}",
        disabled=["persona_id", "nombre", "cedula"],
        column_config={"persona_id": None, "nombre": "Nombre", "cedula": "Cédula",
                       "valor_nomina": st.column_config.NumberColumn("Valor nómina ($)", min_value=0, step=1000, format="%d")})
    st.caption(f"Total nómina del mes: $ {editada['valor_nomina'].sum():,.0f}".replace(",", "."))
    if st.button("💾 Guardar nómina", key="guardar_nomina"):
        for r in editada.itertuples():
            ejecutar(con, "INSERT OR REPLACE INTO nomina_mes (persona_id, anio, mes, valor_nomina) VALUES (?,?,?,?)",
                     (int(r.persona_id), anio, mes, float(r.valor_nomina or 0)))
        st.success("Nómina guardada.")

    st.divider()
    st.markdown("##### Alimentación del mes")
    ali = leer_sql(con, "SELECT * FROM alimentacion_mes WHERE anio = ? AND mes = ?", (anio, mes))
    comidas = resumen_alimentacion(con, anio, mes)
    ini, fin = rango_mes(anio, mes)
    cocina = leer_sql(con, "SELECT COALESCE(SUM(horas),0) AS h FROM registros WHERE cod = 8 AND fecha >= ? AND fecha < ?",
                      (ini, fin))["h"][0]
    c1, c2, c3 = st.columns(3)
    mercado = c1.number_input("Valor del mercado (víveres, carne, verduras) $", min_value=0.0, step=10000.0,
                              value=float(ali["valor_mercado"][0] or 0) if not ali.empty else 0.0, key=f"merc_{anio}_{mes}")
    c2.metric("Comidas registradas en Captura", f"{comidas:,}".replace(",", "."))
    manual = c3.number_input("Valor por comida a mano $ (opcional)", min_value=0.0, step=500.0,
                             value=float(ali["valor_por_comida"][0] or 0) if not ali.empty and ali["n_comidas"][0] == -1 else 0.0,
                             key=f"vcm_{anio}_{mes}",
                             help="Úsalo cuando faltan facturas del mercado. Si lo dejas en 0 se calcula: mercado ÷ comidas.")
    valor = manual if manual > 0 else (mercado / comidas if comidas else 0)
    st.caption(f"Valor por comida: **$ {valor:,.0f}**".replace(",", ".") + ("  (escrito a mano)" if manual > 0 else "")
               + f"  ·  Horas de cocina registradas: {cocina:.1f} (su costo entra por nómina, en CASINO → Alimentación)")
    if not comidas:
        st.info("Aún no hay comidas registradas este mes en Captura de Campo: mientras tanto, el mercado se reparte por horas.")
    if st.button("💾 Guardar alimentación", key="guardar_ali"):
        # n_comidas = -1 marca que el valor por comida se escribió a mano
        ejecutar(con, "INSERT OR REPLACE INTO alimentacion_mes (anio, mes, valor_mercado, n_comidas, valor_por_comida) "
                      "VALUES (?,?,?,?,?)", (anio, mes, mercado, -1 if manual > 0 else comidas, manual if manual > 0 else None))
        st.success("Alimentación guardada.")


# ======================================================================
# Pantalla: Compras
# ======================================================================
def pantalla_compras(cod_finca):
    con = con_finca(cod_finca)
    cat = catalogo()
    productos = leer_sql(con, "SELECT producto, unidad FROM productos ORDER BY producto")
    v = st.session_state.get("v_compra", 0)
    with st.expander("➕ Agregar insumo a la lista (sin compra) — para que salga en Captura de Campo"):
        with st.form("nuevo_insumo", clear_on_submit=True):
            i1, i2, i3, i4 = st.columns([2, 1, 1.2, 1])
            nom_i = i1.text_input("Insumo (ej. ACPM, GLIFOSATO, UREA)")
            uni_i = i2.selectbox("Unidad", ["GAL", "L", "ML", "KG", "G", "BULTO", "UNIDAD", "CC"])
            tipo_i = i3.selectbox("Tipo", ["COMBUSTIBLE", "FERTILIZANTE", "AGROQUÍMICO", "ENMIENDA", "HERRAMIENTA", "OTRO"])
            min_i = i4.number_input("Stock mínimo", min_value=0.0, step=1.0)
            if st.form_submit_button("Agregar insumo"):
                nom_i = " ".join(nom_i.split()).upper()
                if not nom_i:
                    st.error("Falta el nombre del insumo.")
                elif nom_i in set(productos["producto"]):
                    st.error(f"{nom_i} ya está en la lista.")
                else:
                    ejecutar(con, "INSERT INTO productos (producto, unidad, tipo, stock_minimo) VALUES (?,?,?,?)",
                             (nom_i, uni_i, tipo_i, min_i))
                    st.session_state["aviso"] = f"✅ Insumo {nom_i} agregado. Ya sale en Captura de Campo."
                    st.rerun()
    st.markdown("##### Registrar compra")
    nuevo = st.checkbox("Es un producto nuevo (no está en la lista)", key=f"nuevo_prod_{v}")
    c1, c2, c3 = st.columns([2, 1, 1])
    if nuevo or productos.empty:
        producto = c1.text_input("Nombre del producto", key=f"np_{v}").strip().upper()
        unidad = c2.selectbox("Unidad", cat["unidades"]["cod"].tolist(), key=f"nu_{v}")
    else:
        producto = c1.selectbox("Producto", productos["producto"], index=None, key=f"p_{v}")
        unidad = productos.loc[productos["producto"] == producto, "unidad"].iloc[0] if producto else ""
        c2.text_input("Unidad", value=unidad, disabled=True, key=f"u_{v}")
    cantidad = c3.number_input("Cantidad", min_value=0.0, step=1.0, key=f"c_{v}")
    d1, d2, d3, d4 = st.columns(4)
    fecha = d1.date_input("Fecha", value=date.today(), format="DD/MM/YYYY", key=f"f_{v}")
    valor = d2.number_input("Valor total $", min_value=0.0, step=1000.0, key=f"v_{v}")
    proveedor = d3.text_input("Proveedor", key=f"pr_{v}")
    factura = d4.text_input("Factura", key=f"fa_{v}")
    if cantidad and valor:
        st.caption(f"Precio unitario: $ {valor / cantidad:,.0f} por {unidad}".replace(",", "."))
    if st.button("💾 Guardar compra", key="guardar_compra"):
        if not producto or not cantidad or not valor:
            st.error("Faltan producto, cantidad o valor.")
        else:
            ejecutar(con, "INSERT OR IGNORE INTO productos (producto, unidad, tipo, stock_minimo) VALUES (?,?,?,0)",
                     (producto, unidad, ""))
            ejecutar(con, """INSERT INTO compras (fecha, producto, cantidad, unidad, valor_total, precio_unitario,
                             proveedor, factura, bodega) VALUES (?,?,?,?,?,?,?,?,?)""",
                     (fecha.isoformat(), producto, cantidad, unidad, valor, valor / cantidad,
                      proveedor.strip().upper(), factura.strip(), "PRINCIPAL"))
            st.session_state["v_compra"] = v + 1   # limpia el formulario (evita compras duplicadas)
            st.session_state["aviso"] = f"✅ Compra de {producto} guardada."
            st.rerun()

    st.divider()
    st.markdown("##### Existencias (compras − consumos registrados en campo)")
    exist = leer_sql(con, """SELECT p.producto, p.unidad,
            COALESCE((SELECT SUM(cantidad) FROM compras c WHERE c.producto = p.producto), 0) AS comprado,
            COALESCE((SELECT SUM(cant_producto) FROM registros r WHERE r.producto = p.producto), 0)
            + COALESCE((SELECT SUM(cant_producto_2) FROM registros r WHERE r.producto_2 = p.producto), 0) AS consumido
            FROM productos p ORDER BY p.producto""")
    if not exist.empty:
        exist["existencia"] = exist["comprado"] - exist["consumido"]
        st.dataframe(exist, hide_index=True, width="stretch")
    st.markdown("##### Últimas compras")
    st.dataframe(leer_sql(con, "SELECT fecha, producto, cantidad, unidad, valor_total, precio_unitario, proveedor, factura "
                               "FROM compras ORDER BY fecha DESC, compra_id DESC LIMIT 50"), hide_index=True, width="stretch")


# ======================================================================
# Pantalla: Costos (Dashboard Mensual)
# ======================================================================
def pesos(x):
    return f"$ {x:,.0f}".replace(",", ".")


def pantalla_costos(cod_finca):
    con = con_finca(cod_finca)
    anio, mes = selector_mes("cos")
    df = calcular_costos_mes(con, anio, mes)
    if df.empty:
        st.info(f"No hay registros de campo en {MESES[mes - 1]} {anio}.")
        return
    faltan = personas_sin_nomina(con, anio, mes)
    if faltan:
        st.warning("Sin nómina cargada este mes (su mano de obra sale en 0): " + ", ".join(faltan))
    sin_lab = comidas_sin_labores(con, anio, mes)
    if not sin_lab.empty:
        st.warning("Comieron en la finca pero no tienen labores este mes (su alimentación no se reparte): "
                   + ", ".join(f"{r.nombre} ({int(r.comidas)} comidas)" for r in sin_lab.itertuples()))
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Costo total", pesos(df["total"].sum()))
    c2.metric("Mano de obra", pesos(df["mano_obra"].sum()))
    c3.metric("Alimentación", pesos(df["alimentacion"].sum()))
    c4.metric("Insumos", pesos(df["insumos"].sum()))
    c5.metric("Horas", f"{df['horas'].sum():,.1f}".replace(",", "."))

    # Filtros (orden preferido: CECO → Rubro → Ubicación → Actividad)
    f1, f2, f3 = st.columns(3)
    cecos = f1.multiselect("Centro de costo", sorted(df["ceco"].unique()))
    rubros = f2.multiselect("Rubro", sorted(df["rubro"].unique()))
    ubics = f3.multiselect("Ubicación", sorted(df["ubicacion"].unique()))
    v = df.copy()
    if cecos:
        v = v[v["ceco"].isin(cecos)]
    if rubros:
        v = v[v["rubro"].isin(rubros)]
    if ubics:
        v = v[v["ubicacion"].isin(ubics)]

    import plotly.express as px
    g1, g2 = st.columns(2)
    por_rubro = v.groupby("rubro", as_index=False)["total"].sum().sort_values("total")
    g1.plotly_chart(px.bar(por_rubro, x="total", y="rubro", orientation="h", title="Costo por rubro",
                           labels={"total": "$", "rubro": ""}, color_discrete_sequence=[VERDE]), width="stretch")
    por_ubic = v.groupby("ubicacion", as_index=False)["total"].sum().sort_values("total")
    g2.plotly_chart(px.bar(por_ubic, x="total", y="ubicacion", orientation="h", title="Costo por ubicación",
                           labels={"total": "$", "ubicacion": ""}, color_discrete_sequence=["#C8941B"]), width="stretch")

    st.markdown("##### Detalle: CECO → Rubro → Ubicación → Actividad")
    fmt = {c: pesos for c in ["mano_obra", "alimentacion", "insumos", "total"]}
    fmt["horas"] = lambda x: f"{x:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    st.dataframe(v.style.format(fmt), hide_index=True, width="stretch")
    st.download_button("⬇️ Descargar CSV", v.to_csv(index=False).encode("utf-8-sig"),
                       file_name=f"costos_{cod_finca}_{anio}_{mes:02d}.csv", mime="text/csv")

    # Costo por planta en los lotes
    ub = config_finca(cod_finca)["ubicaciones"]
    lotes = ub[(ub["area"] == "LOTE") & pd.to_numeric(ub["n_plantas"], errors="coerce").gt(0)]
    if not lotes.empty:
        st.markdown("##### Costo del mes por planta (lotes)")
        cl = df[df["ubicacion"].isin(lotes["ubicacion"])].groupby("ubicacion", as_index=False)["total"].sum()
        cl = cl.merge(lotes[["ubicacion", "cultivo", "n_plantas"]], on="ubicacion")
        cl["costo_por_planta"] = cl["total"] / pd.to_numeric(cl["n_plantas"])
        st.dataframe(cl.style.format({"total": pesos, "costo_por_planta": pesos}), hide_index=True, width="stretch")


# ======================================================================
# Pantalla: Administración (solo ADMIN)
# ======================================================================
def bloque_datos_finca(cod_finca):
    """Editar nombre, propietario, municipio y área de la finca, y su foto del cabezote."""
    con = con_finca(cod_finca)
    f = config_finca(cod_finca)["finca"]
    st.markdown(f"##### Datos de la finca {cod_finca}")
    with st.form("datos_finca"):
        c1, c2, c3, c4 = st.columns([2.4, 1.6, 1.4, .8])
        nombre = c1.text_input("Nombre", value=f["nombre"][0] if not f.empty else "")
        prop = c2.text_input("Propietario", value=(f["propietario"][0] or "") if not f.empty else "")
        mun = c3.text_input("Municipio", value=(f["municipio"][0] or "") if not f.empty else "")
        area = c4.number_input("Área (ha)", min_value=0.0, step=0.1,
                               value=float(f["area_ha"][0]) if not f.empty and pd.notna(f["area_ha"][0]) else 0.0)
        foto = st.file_uploader("Foto para el cabezote (opcional; se recorta sola en franja)", type=["jpg", "jpeg", "png"])
        if st.form_submit_button("💾 Guardar datos de la finca"):
            nombre = " ".join(nombre.split())
            if not nombre:
                st.error("El nombre no puede quedar vacío.")
            else:
                ejecutar(con, "INSERT OR REPLACE INTO finca (cod_finca, nombre, propietario, municipio, area_ha) VALUES (?,?,?,?,?)",
                         (cod_finca, nombre, prop.strip(), mun.strip(), area or None))
                ejecutar(con_control(), "UPDATE fincas SET nombre = ?, propietario = ?, municipio = ?, area_ha = ? WHERE cod_finca = ?",
                         (nombre, prop.strip(), mun.strip(), area or None, cod_finca))
                if foto is not None:
                    from io import BytesIO
                    from PIL import Image
                    im = Image.open(foto).convert("RGB")
                    w, h = im.size
                    alto = int(w / 5)  # franja 5:1, centrada un poco arriba del medio
                    y0 = max(0, min(h - alto, int(h * 0.42) - alto // 2))
                    im = im.crop((0, y0, w, y0 + alto)).resize((1400, 280))
                    buf = BytesIO()
                    im.save(buf, "JPEG", quality=80, optimize=True)
                    ejecutar(con, "INSERT OR REPLACE INTO imagenes (clave, b64) VALUES ('cabezote', ?)",
                             (base64.b64encode(buf.getvalue()).decode(),))
                    foto_cabezote.clear()
                config_finca.clear()
                st.session_state["aviso"] = f"✅ Datos de {nombre} guardados."
                st.rerun()


def pantalla_admin(cod_finca):
    if cod_finca:
        bloque_datos_finca(cod_finca)
        st.divider()
    st.markdown("##### 1. Catálogo maestro (común a todas las fincas)")
    up = st.file_uploader("Catalogo_Maestro (.xlsx)", type="xlsx", key="up_cat")
    if up and st.button("Cargar catálogo", key="btn_cat"):
        try:
            st.success(cargar_catalogo(st.secrets, up))
            catalogo.clear()
        except Exception as e:
            st.error(f"No se pudo cargar: {e}")

    st.markdown("##### 2. Configuración de una finca (desde su plantilla)")
    fincas_sec = list(st.secrets.get("fincas", {}).keys())
    c1, c2 = st.columns([1, 3])
    cf = c1.selectbox("Finca", fincas_sec, key="adm_finca")
    upf = c2.file_uploader("Plantilla de la finca (.xlsx)", type="xlsx", key="up_finca")
    st.caption("Recargar una finca reemplaza su perfil, actividades y ubicaciones; nunca toca registros, nómina ni compras.")
    if upf and st.button("Cargar finca", key="btn_finca"):
        try:
            st.success(cargar_finca(st.secrets, cf, upf))
            config_finca.clear()
        except Exception as e:
            st.error(f"No se pudo cargar: {e}")

    st.markdown("##### 3. Usuarios")
    with st.form("nuevo_usuario", clear_on_submit=True):
        u1, u2, u3 = st.columns(3)
        usuario = u1.text_input("Usuario (para entrar)")
        nombre = u2.text_input("Nombre")
        rol = u3.selectbox("Rol", ["SUPERVISOR", "DUENO", "ASESOR", "ADMIN"])
        u4, u5 = st.columns([2, 1])
        fincas_u = u4.multiselect("Fincas que puede ver", fincas_sec)
        clave = u5.text_input("Clave (mín. 6)", type="password")
        if st.form_submit_button("Guardar usuario"):
            try:
                st.success(guardar_usuario(st.secrets, usuario, nombre, rol, fincas_u, clave))
            except Exception as e:
                st.error(str(e))
    st.dataframe(leer_sql(con_control(), """SELECT u.usuario, u.nombre, u.rol,
                    (SELECT GROUP_CONCAT(cod_finca, ', ') FROM usuario_finca f WHERE f.usuario = u.usuario) AS fincas,
                    u.activo FROM usuarios u ORDER BY u.rol, u.usuario"""), hide_index=True, width="stretch")


# ======================================================================
# Pantalla: Monitoreo Cítricos (antes JP_Citrus)
# ======================================================================
COLOR_SEM = {"VERDE": "#2E7D32", "AMARILLO": "#F9A825", "ROJO": "#C62828", "SIN DATOS": "#9E9E9E"}


def lotes_citricos(cod_finca):
    ub = config_finca(cod_finca)["ubicaciones"]
    return ub[(ub["area"] == "LOTE") & ub["cultivo_cod"].fillna("").str.contains("CIT")]


def chip(nombre, sem):
    return (f"<span style='display:inline-block;margin:2px 4px 2px 0;padding:2px 8px;border-radius:10px;"
            f"background:{COLOR_SEM.get(sem, '#9E9E9E')};color:white;font-size:.78rem'>{nombre}</span>")


def plan_muestreo(con, lotes, pct_finca=None, ajustes=None):
    """Árboles a muestrear por lote = plantas × % de muestreo (del lote o, si está vacío, el de la finca), hacia arriba."""
    pf = parametros_finca(con)["pct_muestreo"] if pct_finca is None else pct_finca
    aj = leer_sql(con, "SELECT ubicacion, pct_muestreo FROM cit_lotes") if ajustes is None else ajustes[["ubicacion", "pct_muestreo"]]
    aj = dict(zip(aj["ubicacion"], aj["pct_muestreo"]))
    res = resumen_visitas(con, None, date.today().isoformat())
    ult = res.sort_values("fecha").groupby("ubicacion").tail(1).set_index("ubicacion") if not res.empty else pd.DataFrame()
    filas = []
    for r in lotes.itertuples():
        plantas = int(pd.to_numeric(r.n_plantas, errors="coerce") or 0) if pd.notna(r.n_plantas) else 0
        pl = aj.get(r.ubicacion)
        pct = float(pl) if pl is not None and pd.notna(pl) else float(pf)
        u = ult.loc[r.ubicacion] if not ult.empty and r.ubicacion in ult.index else None
        filas.append({"Lote": r.ubicacion, "Plantas": plantas, "% muestreo": pct,
                      "Origen del %": "ajuste del lote" if pl is not None and pd.notna(pl) else "de la finca",
                      "Árboles a muestrear": math.ceil(plantas * pct - 1e-9) if plantas else 0,
                      "Última visita": u["fecha"] if u is not None else "—",
                      "Días": (date.today() - pd.to_datetime(u["fecha"]).date()).days if u is not None else None,
                      "Semáforo": u["sem_acaros"] if u is not None else "SIN DATOS"})
    return pd.DataFrame(filas)


def tarjetas_plan(plan):
    html = ["<div style='display:grid;grid-template-columns:repeat(auto-fill,minmax(170px,1fr));gap:.6rem;margin:.1rem 0 .4rem'>"]
    for r in plan.itertuples():
        c = COLOR_SEM.get(r.Semáforo, "#9E9E9E")
        html.append(f"<div style='border:1px solid #E3E8EF;border-left:5px solid {c};border-radius:10px;padding:.55rem .75rem;background:#fff;line-height:1.45'>"
                    f"<div style='display:flex;justify-content:space-between;align-items:baseline'><b style='color:#1F3A5F'>{r.Lote}</b>"
                    f"<span style='font-size:1.45rem;font-weight:800;color:#1C2430'>{r._5}</span></div>"
                    f"<div style='font-size:.74rem;color:#6B7685'>{r.Plantas:,} plantas × {r._3 * 100:g} % · árboles a muestrear".replace(",", ".")
                    + f"<br>Última visita: {r._6}{f' (hace {r.Días:.0f} d)' if pd.notna(r.Días) else ''}</div></div>")
    total = int(plan["Árboles a muestrear"].sum())
    html.append(f"<div style='border-radius:10px;padding:.35rem .6rem;background:#EEF3F9;display:flex;flex-direction:column;justify-content:center'>"
                f"<span style='font-size:.74rem;color:#6B7685'>Total por ronda</span><b style='font-size:1.45rem;color:#1F3A5F'>{total} árboles</b></div></div>")
    st.markdown("".join(html), unsafe_allow_html=True)


def pantalla_citricos(cod_finca):
    con = con_finca(cod_finca)
    lotes = lotes_citricos(cod_finca)
    if lotes.empty:
        st.info("Esta finca no tiene lotes de cítricos. En la plantilla, pon CÍTRICOS, NARANJA o LIMÓN en la columna CULTIVO.")
        return
    rol = st.session_state["rol"]
    nombres = []
    if rol in ("ADMIN", "ASESOR", "SUPERVISOR"):
        nombres.append("📝 Formulario de monitoreo")   # primero: es lo que más se usa
    nombres.append("📊 Tablero")
    if rol in ("ADMIN", "ASESOR"):
        nombres += ["Parámetros", "Visitas guardadas"]
    if rol == "ADMIN":
        nombres.append("Importar histórico")
    sub = st.tabs(nombres)
    pantallas = {"📊 Tablero": cit_tablero, "📝 Formulario de monitoreo": cit_nueva_visita, "Parámetros": cit_parametros,
                 "Visitas guardadas": cit_visitas_guardadas, "Importar histórico": cit_importar}
    for n, t in zip(nombres, sub):
        with t:
            pantallas[n](con, cod_finca, lotes)


def cit_tablero(con, cod_finca, lotes):
    import plotly.graph_objects as go
    c1, c2, c3 = st.columns([1, 1, 2])
    hoy = date.today()
    desde = c1.date_input("Desde", value=date(hoy.year - 1, hoy.month, 1), format="DD/MM/YYYY", key="cit_desde")
    hasta = c2.date_input("Hasta", value=hoy, format="DD/MM/YYYY", key="cit_hasta")
    sel = c3.multiselect("Lotes", lotes["ubicacion"].tolist(), key="cit_lotes")
    df = resumen_visitas(con, desde.isoformat(), hasta.isoformat())
    if df.empty:
        st.info("No hay visitas de monitoreo en ese periodo.")
        return
    if sel:
        df = df[df["ubicacion"].isin(sel)]
    p = parametros_finca(con)

    st.markdown("##### Última visita de cada lote")
    ult = df.sort_values("fecha").groupby("ubicacion").tail(1).sort_values("ubicacion")
    cols = st.columns(min(len(ult), 5) or 1)
    for k, r in enumerate(ult.itertuples()):
        with cols[k % len(cols)]:
            color = COLOR_SEM.get(r.sem_acaros, "#9E9E9E")
            st.markdown(
                f"<div style='border:1px solid #ddd;border-left:6px solid {color};border-radius:8px;padding:8px 10px;margin-bottom:8px'>"
                f"<div style='font-weight:700'>{r.ubicacion}</div>"
                f"<div style='font-size:.8rem;color:#666'>{r.fecha} · {r.arboles_evaluados} árboles</div>"
                f"<div style='font-size:1.5rem;font-weight:800;color:{color}'>{r.umbral:.2f}</div>"
                f"<div style='font-size:.75rem;color:#666'>umbral de acción ácaros</div>"
                + chip("Ácaros", r.sem_acaros) + chip("Diaphorina", r.sem_diaphorina) + chip("Áfidos", r.sem_afidos)
                + chip("Trips", r.sem_trips) + chip("Antracnosis", r.sem_antracnosis) + "</div>",
                unsafe_allow_html=True)

    st.markdown("##### Umbral de acción de ácaros en el tiempo")
    fig = go.Figure()
    for lote, g in df.sort_values("fecha").groupby("ubicacion"):
        fig.add_trace(go.Scatter(x=g["fecha"], y=g["umbral"], mode="lines+markers", name=lote))
    fig.add_hline(y=p["acaros_alerta"], line_dash="dash", line_color=COLOR_SEM["AMARILLO"], annotation_text="alerta")
    fig.add_hline(y=p["acaros_aplicacion"], line_dash="dash", line_color=COLOR_SEM["ROJO"], annotation_text="aplicación")
    fig.update_layout(height=380, margin=dict(l=10, r=10, t=10, b=10), yaxis_title="Índice (blanco + tostador)",
                      legend=dict(orientation="h"))
    st.plotly_chart(fig, width="stretch")

    st.markdown("##### Otras plagas: % de árboles con presencia")
    plaga = st.selectbox("Plaga", ["diaphorina", "trips", "afidos", "antracnosis", "flor", "mg_fruto", "mg_hoja"],
                         format_func=lambda x: {"diaphorina": "Diaphorina", "trips": "Trips", "afidos": "Áfidos",
                                                "antracnosis": "Antracnosis (sobre caída de pétalo)", "flor": "Árboles con flor",
                                                "mg_fruto": "Mancha grasienta fruto", "mg_hoja": "Mancha grasienta hoja"}[x])
    fig2 = go.Figure()
    for lote, g in df.sort_values("fecha").groupby("ubicacion"):
        fig2.add_trace(go.Scatter(x=g["fecha"], y=g[plaga] * 100, mode="lines+markers", name=lote))
    lim = {"diaphorina": "diaph", "trips": "trips", "afidos": "afidos", "antracnosis": "antrac"}.get(plaga)
    if lim:
        fig2.add_hline(y=p[f"{lim}_alerta"] * 100, line_dash="dash", line_color=COLOR_SEM["AMARILLO"], annotation_text="alerta")
        fig2.add_hline(y=p[f"{lim}_aplicacion"] * 100, line_dash="dash", line_color=COLOR_SEM["ROJO"], annotation_text="aplicación")
    fig2.update_layout(height=320, margin=dict(l=10, r=10, t=10, b=10), yaxis_title="% de árboles", legend=dict(orientation="h"))
    st.plotly_chart(fig2, width="stretch")

    st.markdown("##### Detalle por visita")
    vista = df[["fecha", "ubicacion", "monitor", "arboles_evaluados", "meta_arboles", "campo_lupa", "acaros_blancos",
                "acaros_tostadores", "indice_blanco", "indice_tostador", "umbral", "sem_acaros", "incidencia_blanco",
                "incidencia_tostador", "diaphorina", "sem_diaphorina", "afidos", "sem_afidos", "trips", "sem_trips",
                "antracnosis", "sem_antracnosis", "flor", "mg_hoja", "mg_fruto"]].sort_values(["fecha", "ubicacion"], ascending=[False, True])
    pct = lambda x: f"{x * 100:.1f}%"
    fmt = {c: pct for c in ["incidencia_blanco", "incidencia_tostador", "diaphorina", "afidos", "trips", "antracnosis",
                            "flor", "mg_hoja", "mg_fruto"]}
    fmt.update({"indice_blanco": "{:.3f}", "indice_tostador": "{:.3f}", "umbral": "{:.3f}", "campo_lupa": "{:.1f}"})
    pintar = lambda v: f"color:white;background-color:{COLOR_SEM[v]}" if v in COLOR_SEM else ""
    st.dataframe(vista.style.format(fmt, na_rep="").map(pintar, subset=[c for c in vista.columns if c.startswith("sem_")]),
                 hide_index=True, width="stretch")
    st.download_button("⬇️ Descargar CSV", vista.to_csv(index=False).encode("utf-8-sig"),
                       file_name=f"monitoreo_citricos_{cod_finca}.csv", mime="text/csv")


def cit_nueva_visita(con, cod_finca, lotes):
    v = st.session_state.get("v_cit", 0)
    st.markdown("<div style='font-size:.78rem;font-weight:700;letter-spacing:.06em;color:#1F3A5F;text-transform:uppercase'>"
                "Plan de muestreo · árboles a muestrear por lote (plantas × % de muestreo, hacia arriba)</div><div style='height:.5rem'></div>", unsafe_allow_html=True)
    tarjetas_plan(plan_muestreo(con, lotes))
    st.markdown("<div style='font-size:.78rem;font-weight:700;letter-spacing:.06em;color:#1F3A5F;"
                "text-transform:uppercase;margin:1.1rem 0 .55rem;padding-top:.8rem;border-top:1px dashed #DDE4EE'>Formulario de monitoreo de plagas · una fila por árbol muestreado</div>",
                unsafe_allow_html=True)
    c1, c2, c3, c4 = st.columns(4)
    lote = c1.selectbox("Lote", lotes["ubicacion"].tolist(), index=0, key=f"cit_lote_{v}")
    fecha = c2.date_input("Fecha", value=date.today(), format="DD/MM/YYYY", key=f"cit_fecha_{v}")
    if not lote:
        st.caption("Escoge el lote para empezar.")
        return
    base = parametros_lote(con, lote)
    pct = c3.selectbox("% de muestreo", OPCIONES_MUESTREO, index=OPCIONES_MUESTREO.index(base["pct_muestreo"])
                       if base["pct_muestreo"] in OPCIONES_MUESTREO else 4, format_func=lambda x: f"{x * 100:g}%",
                       key=f"cit_pct_{v}")
    personal = leer_sql(con, "SELECT nombre FROM personal WHERE activo = 1 ORDER BY nombre")["nombre"].tolist()
    monitor = c4.selectbox("Monitor", personal, index=None, placeholder="Escoge quién monitoreó", key=f"cit_mon_{v}") if personal else \
        c4.text_input("Monitor", key=f"cit_mon_{v}").upper()
    p = parametros_lote(con, lote, pct)
    meta = math.ceil(p["arboles_lote"] * pct - 1e-9) if p["arboles_lote"] else 20
    st.markdown(f"<div style='background:#EEF3F9;border-radius:10px;padding:.7rem 1rem;font-size:.92rem;margin:.6rem 0 .5rem'>"
                f"{lote}: {p['arboles_lote']:,} plantas × {pct * 100:g} % = <b style='font-size:1.2rem;color:#1F3A5F'>{meta} árboles a muestrear</b>"
                f"<span style='color:#6B7685'> · frutos por árbol {p['frutos_por_arbol']:g} · factor lupa {p['factor_lupa']:g}</span></div>".replace(",", "."),
                unsafe_allow_html=True)
    st.markdown("<div style='font-size:.85rem;color:#5E6B7A;margin:.2rem 0 .6rem'>Ácaros: <b>AB</b> = blanco, <b>AT</b> = tostador, "
                "contados por tamaño de fruto. Marca las casillas con presencia.</div>", unsafe_allow_html=True)
    plantilla = pd.DataFrame({"numero_arbol": range(1, meta + 1)})
    for c in CONTEOS:
        plantilla[c] = 0
    for c in SI_NO:
        plantilla[c] = False
    plantilla["observaciones"] = ""
    config = {"numero_arbol": st.column_config.NumberColumn("Árbol", disabled=True, width="small")}
    config.update({c: st.column_config.NumberColumn(NOMBRES[c], min_value=0, step=1, width="small") for c in CONTEOS})
    config.update({c: st.column_config.CheckboxColumn(NOMBRES[c], width="small") for c in SI_NO})
    config["observaciones"] = st.column_config.TextColumn("Observaciones")
    arboles = st.data_editor(plantilla, hide_index=True, width="stretch", num_rows="dynamic", column_config=config,
                             key=f"cit_grid_{v}_{lote}_{meta}")
    arboles = arboles.dropna(subset=["numero_arbol"])
    r = calcular_visita(arboles, p)
    color = COLOR_SEM.get(r["sem_acaros"], "#9E9E9E")
    st.markdown(f"<div style='font-size:1.1rem'>Umbral de acción ácaros: <b style='color:{color}'>{r['umbral']:.3f}</b> "
                f"(alerta {p['acaros_alerta']:g} · aplicación {p['acaros_aplicacion']:g})</div>"
                + chip("Ácaros", r["sem_acaros"]) + chip(f"Diaphorina {r['diaphorina'] * 100:.0f}%", r["sem_diaphorina"])
                + chip(f"Áfidos {r['afidos'] * 100:.0f}%", r["sem_afidos"]) + chip(f"Trips {r['trips'] * 100:.0f}%", r["sem_trips"])
                + chip(f"Antracnosis {r['antracnosis'] * 100:.0f}%", r["sem_antracnosis"]), unsafe_allow_html=True)
    obs = st.text_input("Observaciones de la visita", key=f"cit_obs_{v}")
    if st.button("💾 Guardar visita", key="cit_guardar"):
        if not monitor:
            st.error("Escoge el monitor.")
            return
        guardar_visita(con, lote, fecha.isoformat(), arboles, monitor=monitor, observaciones=obs,
                       pct_muestreo=pct, usuario=st.session_state["usuario"])
        st.session_state["v_cit"] = v + 1
        st.session_state["aviso"] = f"✅ Visita de {lote} guardada: {len(arboles)} árboles, umbral {r['umbral']:.3f} ({r['sem_acaros']})."
        st.rerun()


def cit_parametros(con, cod_finca, lotes):
    st.markdown("##### Parámetros de la finca")
    p = parametros_finca(con)
    tabla = pd.DataFrame([{"clave": k, "parámetro": d, "valor": p[k]} for k, (_, d) in PARAMETROS.items()])
    ed = st.data_editor(tabla, hide_index=True, width="stretch", disabled=["clave", "parámetro"],
                        column_config={"clave": None, "valor": st.column_config.NumberColumn("Valor", format="%.3f")},
                        key="cit_par_finca")
    st.markdown("##### Ajustes por lote (vacío = el de la finca)")
    actual = leer_sql(con, "SELECT * FROM cit_lotes")
    tl = lotes[["ubicacion", "n_plantas"]].merge(actual, on="ubicacion", how="left")
    edl = st.data_editor(tl, hide_index=True, width="stretch", disabled=["ubicacion", "n_plantas"],
                         column_config={"ubicacion": "Lote", "n_plantas": "Árboles (de Ubicaciones)",
                                        "pct_muestreo": st.column_config.NumberColumn("% muestreo", format="%.3f"),
                                        "frutos_por_arbol": st.column_config.NumberColumn("Frutos por árbol"),
                                        "factor_lupa": st.column_config.NumberColumn("Factor lupa")},
                         key="cit_par_lotes")
    pct_finca = float(ed.loc[ed["clave"] == "pct_muestreo", "valor"].iloc[0])
    st.markdown("##### Así queda el muestreo por lote")
    vista = plan_muestreo(con, lotes, pct_finca=pct_finca, ajustes=edl)
    st.dataframe(vista[["Lote", "Plantas", "% muestreo", "Origen del %", "Árboles a muestrear"]], hide_index=True, width="stretch",
                 column_config={"% muestreo": st.column_config.NumberColumn(format="percent")})
    st.caption(f"Total por ronda: {int(vista['Árboles a muestrear'].sum())} árboles. Cambia el % en la tabla de la finca "
               "(todos los lotes) o en la de ajustes por lote, y guarda.")
    if st.button("💾 Guardar parámetros", key="cit_guardar_par"):
        for r in ed.itertuples():
            ejecutar(con, "INSERT OR REPLACE INTO cit_parametros (clave, valor) VALUES (?,?)", (r.clave, float(r.valor)))
        for r in edl.itertuples():
            vals = [None if pd.isna(x) else float(x) for x in (r.pct_muestreo, r.frutos_por_arbol, r.factor_lupa)]
            ejecutar(con, "INSERT OR REPLACE INTO cit_lotes (ubicacion, pct_muestreo, frutos_por_arbol, factor_lupa) "
                          "VALUES (?,?,?,?)", [r.ubicacion] + vals)
        st.success("Parámetros guardados.")


def cit_visitas_guardadas(con, cod_finca, lotes):
    vis = leer_sql(con, """SELECT v.id, v.fecha, v.ubicacion, v.monitor, v.origen,
                           (SELECT COUNT(*) FROM cit_arboles a WHERE a.visita_id = v.id) AS arboles
                           FROM cit_visitas v ORDER BY v.fecha DESC, v.ubicacion""")
    if vis.empty:
        st.info("Todavía no hay visitas.")
        return
    st.dataframe(vis.drop(columns="id"), hide_index=True, width="stretch")
    etiquetas = {r.id: f"{r.fecha} · {r.ubicacion} · {r.monitor or ''} · {r.arboles} árboles" for r in vis.itertuples()}
    elegida = st.selectbox("Eliminar una visita", list(etiquetas), format_func=etiquetas.get, index=None, key="cit_del")
    if elegida:
        if st.checkbox("Confirmo que quiero eliminar esta visita y sus árboles", key="cit_del_ok"):
            if st.button("Eliminar visita", key="cit_del_btn"):
                con.execute("DELETE FROM cit_arboles WHERE visita_id = ?", (elegida,))
                ejecutar(con, "DELETE FROM cit_visitas WHERE id = ?", (elegida,))
                st.session_state["aviso"] = "Visita eliminada."
                st.rerun()


def cit_importar(con, cod_finca, lotes):
    st.markdown("Sube el Excel de JP_Citrus (**INFORME_TECNICO_CITRICOS**). Se toman sus hojas CAPTURA y PARAMETROS. "
                "Los lotes deben llamarse igual en las Ubicaciones de esta finca. Se puede repetir sin duplicar.")
    nombre_jp = st.text_input("Nombre de la finca en JP_Citrus", value=config_finca(cod_finca)["finca"]["nombre"][0].upper(),
                              key="cit_imp_finca")
    up = st.file_uploader("INFORME_TECNICO_CITRICOS (.xlsx)", type="xlsx", key="cit_imp_up")
    if up and st.button("Importar histórico", key="cit_imp_btn"):
        try:
            with st.spinner("Importando…"):
                st.success(importar_jp_citrus(con, up, nombre_jp, st.session_state["usuario"]))
        except Exception as e:
            st.error(f"No se pudo importar: {e}")


# ======================================================================
# Pantalla: Mapa (lotes y recorridos GPS)
# ======================================================================
SATELITE = "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}"
ESCALA = [(0.0, "#F2C14E"), (0.5, "#BE7629"), (1.0, "#8A2B08")]


def _figura_mapa(pol, satelite, alto=520):
    import plotly.graph_objects as go
    fig = go.Figure()
    lon0, lat0 = pol["lon"].mean(), pol["lat"].mean()
    ext = max(pol["lon"].max() - pol["lon"].min(), pol["lat"].max() - pol["lat"].min(), 1e-4)
    zoom = max(min(15.9 - math.log2(ext / 0.004), 18.5), 10)
    capas = [dict(below="traces", sourcetype="raster", source=[SATELITE])] if satelite else []
    fig.update_layout(map=dict(style="white-bg", center=dict(lon=lon0, lat=lat0), zoom=zoom, layers=capas),
                      height=alto, margin=dict(l=0, r=0, t=0, b=0), legend=dict(orientation="h", y=0.01, x=0.01,
                                                                              bgcolor="rgba(255,255,255,.8)"))
    return fig


def _color_valor(v, vmin, vmax):
    if v is None or pd.isna(v):
        return "#90A4AE"
    f = 0.0 if vmax <= vmin else (v - vmin) / (vmax - vmin)
    # amarillo dorado → café rojizo (se ve bien como línea sobre blanco y sobre satélite)
    a, b = (242, 193, 78), (138, 43, 8)
    return "#%02X%02X%02X" % tuple(int(a[k] + (b[k] - a[k]) * f) for k in range(3))


def _dibujar_lotes(fig, pol, colores, textos, etiquetas=None):
    """Dibuja solo los linderos de cada lote (sin relleno); el color de la línea muestra el dato escogido."""
    import plotly.graph_objects as go
    sat = bool(fig.layout.map.layers)          # con fondo satelital: linderos sin dato y nombres en blanco
    for (lote, parte), g in pol.groupby(["ubicacion", "parte"]):
        g = g.sort_values("orden")
        c = colores.get(lote, "#455A64")
        if sat and c == "#455A64":
            c = "#FFFFFF"
        fig.add_trace(go.Scattermap(lon=g["lon"], lat=g["lat"], fill="toself", mode="lines",
                                    fillcolor="rgba(0,0,0,0)", line=dict(color=c, width=3), name=lote,
                                    showlegend=False, text=textos.get(lote, lote), hoverinfo="text"))
    cen = pol.groupby("ubicacion")[["lon", "lat"]].mean().reset_index()
    etiquetas = etiquetas or {}
    fig.add_trace(go.Scattermap(lon=cen["lon"], lat=cen["lat"], mode="text",
                                text=[etiquetas.get(u, u) for u in cen["ubicacion"]],
                                textfont=dict(size=13 if sat else 12, color="#FFFFFF" if sat else "#1C2430"), hoverinfo="skip", showlegend=False))


def pantalla_mapa(cod_finca):
    con = con_finca(cod_finca)
    rol = st.session_state["rol"]
    nombres = ["Lotes", "Recorridos"]
    if not lotes_citricos(cod_finca).empty:
        nombres.insert(1, "Monitoreo en campo")
    if rol in ("ADMIN", "ASESOR", "SUPERVISOR"):
        nombres.append("Subir recorridos")
    if rol in ("ADMIN", "ASESOR"):
        nombres.append("Cargar mapa de lotes")
    pant = {"Lotes": mapa_lotes, "Monitoreo en campo": mapa_monitoreo, "Recorridos": mapa_recorridos, "Subir recorridos": mapa_subir_gpx,
            "Cargar mapa de lotes": mapa_cargar_kmz}
    for n, t in zip(nombres, st.tabs(nombres)):
        with t:
            pant[n](con, cod_finca)


PALETA_LOTES = ["#1F77B4", "#E67E22", "#8E44AD", "#C0392B", "#16A085", "#D4AC0D", "#2C3E50", "#E84393", "#6D4C41",
                "#0097A7", "#7F8C8D", "#F39C12"]


def _num(x):
    v = pd.to_numeric(x, errors="coerce")
    return None if v is None or pd.isna(v) else float(v)


def _co(v, dec=1):
    """Número con formato colombiano: 1.234,5"""
    return f"{v:,.{dec}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def fichas_lotes(con, cod_finca, pol, lotes, desde, hasta, reg):
    """Características de cada lote: cultivo, área, plantas, densidad, horas y costo del periodo, última labor, ácaros."""
    ub = config_finca(cod_finca)["ubicaciones"].set_index("ubicacion")
    costos = calcular_costos_mes(con, desde.year, desde.month)
    cst = costos.groupby("ubicacion")["total"].sum() if not costos.empty else pd.Series(dtype=float)
    ult = leer_sql(con, """SELECT r.ubicacion, r.fecha, r.cod, r.actividad FROM registros r
                           JOIN (SELECT ubicacion, MAX(fecha) AS f FROM registros GROUP BY ubicacion) m
                             ON m.ubicacion = r.ubicacion AND m.f = r.fecha""")
    ult = ult.drop_duplicates("ubicacion").set_index("ubicacion") if not ult.empty else pd.DataFrame()
    sem = pd.DataFrame()
    try:
        if not lotes_citricos(cod_finca).empty:
            res = resumen_visitas(con, None, hasta.isoformat())
            if not res.empty:
                sem = res.sort_values("fecha").groupby("ubicacion").tail(1).set_index("ubicacion")
    except Exception:
        pass
    horas = reg.groupby("ubicacion")["horas"].sum() if not reg.empty else pd.Series(dtype=float)
    hoy = date.today()
    fichas = {}
    for l in lotes:
        f = ub.loc[l] if l in ub.index else pd.Series(dtype=object)
        ha = _num(f.get("area_ha"))
        ha_mapa = area_ha(pol[pol["ubicacion"] == l]) if l in set(pol["ubicacion"]) else None
        ha = ha if ha else ha_mapa
        pl = _num(f.get("n_plantas"))
        d = {"cultivo": str(f.get("cultivo") or "—").title(), "alias": str(f.get("alias") or ""),
             "ha_txt": f"{_co(ha)} ha" if ha else "— ha", "plantas_txt": f"{_co(pl, 0)} plantas" if pl else "— plantas",
             "densidad_txt": f"{_co(pl / ha, 0)} plantas/ha" if pl and ha else "",
             "horas": float(horas.get(l, 0)), "costo": float(cst.get(l, 0)), "pl": pl}
        if not ult.empty and l in ult.index:
            u = ult.loc[l]
            dias = (hoy - pd.to_datetime(u["fecha"]).date()).days
            d["ultima"] = f"{int(u['cod'])}-{u['actividad']} · hace {dias} d"
        else:
            d["ultima"] = "Sin labores registradas"
        if not sem.empty and l in sem.index:
            d["acaros"] = (sem.loc[l, "sem_acaros"], sem.loc[l, "fecha"])
        fichas[l] = d
    return fichas


def tarjetas_lotes(lotes, fichas, colores, una_columna=False):
    """Fichas de colores con las características de cada lote (como en AGROCACAY)."""
    cols = "1fr" if una_columna else "repeat(auto-fill,minmax(230px,1fr))"
    html = [f"<div style='display:grid;grid-template-columns:{cols};gap:.45rem;margin:0 0 .4rem'>"]
    for l in lotes:
        d, c = fichas[l], colores.get(l, "#455A64")
        costo = pesos(d["costo"]) if d["costo"] else "—"
        por_pl = f" · {pesos(d['costo'] / d['pl'])}/planta" if d["costo"] and d["pl"] else ""
        acaros = ""
        if "acaros" in d:
            s_, fch = d["acaros"]
            acaros = (f"<div style='margin-top:.35rem'><span style='background:{COLOR_SEM.get(s_, '#9E9E9E')};color:#fff;"
                      f"border-radius:6px;padding:.05rem .45rem;font-size:.7rem;font-weight:700'>ÁCAROS {s_}</span>"
                      f"<span style='font-size:.7rem;color:#6B7685'> visita {fch}</span></div>")
        html.append(
            f"<div style='border:1px solid #E3E8EF;border-radius:12px;overflow:hidden;background:#fff;"
            f"box-shadow:0 2px 8px rgba(18,38,63,.06)'>"
            f"<div style='background:{c};color:#fff;padding:.4rem .7rem;display:flex;justify-content:space-between;align-items:center'>"
            f"<b style='font-size:.95rem'>{l}</b><span style='font-size:.72rem;opacity:.9'>{d['cultivo']}"
            f"{' · ' + d['alias'] if d['alias'] else ''}</span></div>"
            f"<div style='padding:.5rem .7rem;font-size:.8rem;line-height:1.55;color:#1C2430'>"
            f"<div style='display:flex;justify-content:space-between'><span>📐 {d['ha_txt']}</span><span>🌳 {d['plantas_txt']}</span></div>"
            f"<div style='color:#6B7685'>{d['densidad_txt']}</div>"
            f"<div>⏱️ <b>{_co(d['horas'])} h</b> en el periodo</div>"
            f"<div>💲 Costo del mes: <b>{costo}</b><span style='color:#6B7685'>{por_pl}</span></div>"
            f"<div style='color:#6B7685;font-size:.74rem'>Última labor: {d['ultima']}</div>{acaros}</div></div>")
    html.append("</div>")
    st.markdown("".join(html), unsafe_allow_html=True)


def mapa_lotes(con, cod_finca):
    pol = cargar_poligonos(con)
    if pol.empty:
        st.info("Esta finca todavía no tiene el mapa de sus lotes. Cárgalo en la pestaña «Cargar mapa de lotes» (KMZ o KML de Google Earth).")
        return
    cat = catalogo()
    # Mapa a la izquierda; a la derecha los filtros y las fichas de los lotes: todo en un pantallazo
    m_izq, m_der = st.columns([2.1, 1], gap="small")
    c1 = m_der.container()
    c2, c3 = m_der.columns(2)
    c4 = m_der
    opciones = ["Características del lote", "Costo del mes", "Horas de una labor", "Días desde una labor"]
    if not lotes_citricos(cod_finca).empty:
        opciones.append("Semáforo ácaros (cítricos)")
    ver = c1.selectbox("Ver en el mapa", opciones, key="mapa_ver")
    hoy = date.today()
    desde = c2.date_input("Desde", value=hoy.replace(day=1), format="DD/MM/YYYY", key="mapa_desde")
    hasta = c3.date_input("Hasta", value=hoy, format="DD/MM/YYYY", key="mapa_hasta")
    satelite = c4.toggle("Fondo satelital", value=True, key="mapa_sat")
    reg = leer_sql(con, """SELECT r.fecha, r.ubicacion, r.cod, r.actividad, r.rubro, r.horas, r.cantidad, r.unidad,
                                  r.equipo_1, r.equipo_2, r.producto, r.cant_producto, r.producto_2, r.cant_producto_2,
                                  r.objetivo, p.nombre AS persona
                           FROM registros r LEFT JOIN personal p ON p.persona_id = r.persona_id
                           WHERE r.fecha >= ? AND r.fecha <= ?""", (desde.isoformat(), hasta.isoformat()))
    colores, valores, leyenda, etiquetas = {}, {}, "", {}
    lotes = sorted(pol["ubicacion"].unique())
    fichas = fichas_lotes(con, cod_finca, pol, lotes, desde, hasta, reg)
    if ver == "Características del lote":
        colores = {l: PALETA_LOTES[i % len(PALETA_LOTES)] for i, l in enumerate(lotes)}
        etiquetas = {l: f"{l}<br>{fichas[l]['ha_txt']} · {fichas[l]['plantas_txt']}" for l in lotes}
        textos = {l: f"<b>{l}</b><br>{fichas[l]['cultivo']}<br>{fichas[l]['ha_txt']} · {fichas[l]['plantas_txt']}"
                     f"<br>{fichas[l]['densidad_txt']}" for l in lotes}
        leyenda = "Cada lote con su color; debajo del mapa está la ficha de cada uno."
    elif ver in ("Horas de una labor", "Días desde una labor"):
        acts = cat["actividades"].sort_values("cod")
        etiq = {int(r.cod): f"{int(r.cod)}-{r.actividad}" for r in acts.itertuples()}
        cod = m_der.selectbox("Labor", list(etiq), format_func=etiq.get, key="mapa_labor",
                           index=list(etiq).index(41) if 41 in etiq else 0)
        if ver == "Horas de una labor":
            h = reg[reg["cod"] == cod].groupby("ubicacion")["horas"].sum()
            valores = {l: float(h.get(l, 0)) for l in lotes}
            vmax = max(valores.values()) if valores else 0
            colores = {l: (_color_valor(v, 0, vmax) if v > 0 else "#455A64") for l, v in valores.items()}
            leyenda = "Lindero más rojizo = más horas en el periodo. Gris oscuro = no se hizo la labor."
            textos = {l: f"{l}<br>{etiq[cod]}: {v:.1f} h" for l, v in valores.items()}
        else:
            ult = leer_sql(con, "SELECT ubicacion, MAX(fecha) AS f FROM registros WHERE cod = ? GROUP BY ubicacion", (cod,))
            dias = {r.ubicacion: (hoy - pd.to_datetime(r.f).date()).days for r in ult.itertuples()}
            colores = {l: ("#2E7D32" if dias.get(l, 999) <= 15 else "#F9A825" if dias.get(l, 999) <= 30 else "#C62828")
                       for l in lotes}
            leyenda = "Color del lindero — Verde: hecha hace 15 días o menos · Amarillo: 16 a 30 días · Rojo: más de 30 días o nunca."
            textos = {l: f"{l}<br>{etiq[cod]}: " + (f"hace {dias[l]} días" if l in dias else "nunca") for l in lotes}
    elif ver == "Costo del mes":
        df = calcular_costos_mes(con, desde.year, desde.month)
        cst = df.groupby("ubicacion")["total"].sum() if not df.empty else pd.Series(dtype=float)
        ub = config_finca(cod_finca)["ubicaciones"].set_index("ubicacion")
        valores = {l: float(cst.get(l, 0)) for l in lotes}
        vmax = max(valores.values()) if valores else 0
        colores = {l: (_color_valor(v, 0, vmax) if v > 0 else "#455A64") for l, v in valores.items()}
        leyenda = f"Costo de {MESES[desde.month - 1]} {desde.year} (mes de la fecha «Desde»). Lindero amarillo = poco costo, café rojizo = más costo; gris oscuro = sin costo."
        textos = {}
        for l, v in valores.items():
            pl = pd.to_numeric(ub["n_plantas"].get(l), errors="coerce") if l in ub.index else None
            textos[l] = f"{l}<br>{pesos(v)}" + (f"<br>{pesos(v / pl)} por planta" if pl and pl > 0 else "")
    else:
        res = resumen_visitas(con, None, hasta.isoformat())
        ult = res.sort_values("fecha").groupby("ubicacion").tail(1).set_index("ubicacion") if not res.empty else pd.DataFrame()
        colores = {l: COLOR_SEM.get(ult["sem_acaros"].get(l), "#455A64") if not ult.empty else "#455A64" for l in lotes}
        leyenda = "Semáforo de ácaros de la última visita de monitoreo (color del lindero). Gris oscuro = sin visitas."
        textos = {l: (f"{l}<br>Última visita {ult.loc[l, 'fecha']}<br>Umbral {ult.loc[l, 'umbral']:.2f} ({ult.loc[l, 'sem_acaros']})"
                      if not ult.empty and l in ult.index else f"{l}<br>sin visitas") for l in lotes}

    fig = _figura_mapa(pol, satelite)
    _dibujar_lotes(fig, pol, colores, textos, etiquetas)
    with m_izq:
        st.plotly_chart(fig, width="stretch", config={"scrollZoom": True})
        st.caption(leyenda + "  Pasa el cursor (o toca en el celular) sobre un lote para ver su dato.")
    with m_der.container(height=330 if len(lotes) > 2 else "content", border=False):
        tarjetas_lotes(lotes, fichas, colores if ver == "Características del lote"
                       else {l: PALETA_LOTES[i % len(PALETA_LOTES)] for i, l in enumerate(lotes)}, una_columna=True)

    st.markdown("##### Actividades de un lote")
    lote = st.selectbox("Lote", lotes, index=None, placeholder="Escoge un lote", key="mapa_lote_det")
    if lote:
        d = reg[reg["ubicacion"] == lote]
        a1, a2, a3 = st.columns(3)
        a1.metric("Registros en el periodo", len(d))
        a2.metric("Horas", f"{d['horas'].sum():,.1f}".replace(",", "."))
        rec = leer_sql(con, """SELECT COALESCE(SUM(l.minutos),0) AS m FROM recorrido_lotes l JOIN recorridos r ON r.id = l.recorrido_id
                               WHERE l.ubicacion = ? AND r.fecha >= ? AND r.fecha <= ?""", (lote, desde.isoformat(), hasta.isoformat()))
        a3.metric("Minutos de recorrido GPS", f"{rec['m'][0]:,.0f}".replace(",", "."))
        if d.empty:
            st.caption("No hay labores registradas en este lote en el periodo.")
        else:
            res_lab = d.groupby(["cod", "actividad"], as_index=False).agg(veces=("fecha", "count"), horas=("horas", "sum"),
                                                                           ultima=("fecha", "max"))
            st.dataframe(res_lab.sort_values("ultima", ascending=False), hide_index=True, width="stretch")
            st.dataframe(d.sort_values("fecha", ascending=False)[["fecha", "cod", "actividad", "persona", "horas", "cantidad",
                                                                   "unidad", "equipo_1", "producto", "cant_producto", "equipo_2",
                                                                   "producto_2", "cant_producto_2", "objetivo"]],
                         hide_index=True, width="stretch")


def mapa_monitoreo(con, cod_finca):
    """Recorrido del monitor, árboles muestreados (con su GPS) y resultados de la visita, sobre el mapa."""
    import plotly.graph_objects as go
    from mapas import lotes_de_puntos
    hoy = date.today()
    m_izq, m_der = st.columns([2.1, 1], gap="small")
    c2, c3 = m_der.columns(2)
    desde = c2.date_input("Desde", value=hoy - pd.Timedelta(days=30), format="DD/MM/YYYY", key="mon_desde")
    hasta = c3.date_input("Hasta", value=hoy, format="DD/MM/YYYY", key="mon_hasta")
    vis = leer_sql(con, """SELECT v.*, (SELECT COUNT(*) FROM cit_arboles a WHERE a.visita_id = v.id) AS n,
                                  (SELECT COUNT(*) FROM cit_arboles a WHERE a.visita_id = v.id AND a.lat IS NOT NULL) AS n_gps
                           FROM cit_visitas v WHERE v.fecha >= ? AND v.fecha <= ? ORDER BY v.fecha DESC, v.hora_inicio DESC""",
                   (desde.isoformat(), hasta.isoformat()))
    if vis.empty:
        m_der.info("No hay visitas de monitoreo en esas fechas.")
        return
    etq = {r.id: f"{r.fecha} · {r.ubicacion} · {r.monitor or '—'} · {r.n} árb." + (" · 📍 GPS" if r.n_gps else "")
           for r in vis.itertuples()}
    vid = m_der.selectbox("Visita", list(etq), format_func=etq.get, key="mon_vis")
    ver = m_der.selectbox("Colorear árboles por", ["Ácaros (índice del árbol)", "Diaphorina", "Trips", "Áfidos",
                                                   "Caída de pétalo con antracnosis", "Mancha grasienta (hoja o fruto)"], key="mon_ver")
    satelite = m_der.toggle("Fondo satelital", value=True, key="mon_sat")
    v = vis[vis["id"] == vid].iloc[0]
    arb = leer_sql(con, "SELECT * FROM cit_arboles WHERE visita_id = ? ORDER BY numero_arbol", (vid,))
    p = parametros_lote(con, v["ubicacion"], v["pct_muestreo"])
    r = calcular_visita(arb, p)
    pol = cargar_poligonos(con)
    # Color de cada árbol
    for c in CONTEOS + SI_NO:
        arb[c] = pd.to_numeric(arb[c], errors="coerce").fillna(0)
    campo1 = p["frutos_por_arbol"] * p["factor_lupa"]
    arb["indice"] = (arb[[c for c in CONTEOS]].sum(axis=1)) / campo1
    if ver.startswith("Ácaros"):
        arb["nivel"] = arb["indice"].apply(lambda x: "ROJO" if x >= p["acaros_aplicacion"] else "AMARILLO" if x >= p["acaros_alerta"] else "VERDE")
    else:
        col = {"Diaphorina": ["diaphorina"], "Trips": ["trips"], "Áfidos": ["afidos"],
               "Caída de pétalo con antracnosis": ["caida_petalo_antracnosis"], "Mancha grasienta (hoja o fruto)": ["mg_hoja", "mg_fruto"]}[ver]
        arb["nivel"] = arb[col].sum(axis=1).apply(lambda x: "ROJO" if x > 0 else "VERDE")
    def texto_arbol(a):
        ab = sum(a[f"ab_{t}"] for t in ("terminal", "canica", "pinpon", "tenis"))
        at = sum(a[f"at_{t}"] for t in ("terminal", "canica", "pinpon", "tenis"))
        marcas = [NOMBRES[c] for c in SI_NO if a[c]]
        return (f"<b>Árbol {int(a['numero_arbol'])}</b><br>Ácaros blancos {int(ab)} · tostadores {int(at)} · índice {a['indice']:.2f}"
                + (f"<br>{', '.join(marcas)}" if marcas else "")
                + (f"<br>{str(a['capturado_en'])[11:16]} · GPS ±{a['precision_m']:.0f} m" if pd.notna(a.get("lat")) else "")
                + (f"<br>{a['dist_plan_m']:.0f} m del punto planeado" if pd.notna(a.get("dist_plan_m")) else "")
                + (f"<br><i>{a['observaciones']}</i>" if a.get("observaciones") else ""))
    con_gps = arb.dropna(subset=["lat", "lon"]) if "lat" in arb.columns else arb.iloc[0:0]
    trazo = None
    if v.get("recorrido_id"):
        rec = leer_sql(con, "SELECT * FROM recorridos WHERE id = ?", (v["recorrido_id"],))
        if not rec.empty:
            trazo = trazo_df(rec["trazo"][0], rec["inicio"][0])
            km = rec["km"][0]
    with m_izq:
        base = pol if not pol.empty else pd.DataFrame({"lon": con_gps["lon"], "lat": con_gps["lat"], "ubicacion": "", "parte": 0, "orden": 0})
        if base.empty:
            st.info("Esta visita no tiene puntos GPS (se capturó en el PC o en una versión anterior). Abajo están sus resultados.")
        else:
            foco = pol[pol["ubicacion"] == v["ubicacion"]] if not pol.empty and (pol["ubicacion"] == v["ubicacion"]).any() else base
            fig = _figura_mapa(foco if con_gps.empty else pd.concat([foco[["lon", "lat"]], con_gps[["lon", "lat"]]]), satelite)
            if not pol.empty:
                _dibujar_lotes(fig, pol, {l: ("#E8C766" if l == v["ubicacion"] else "#90A4AE") for l in pol["ubicacion"].unique()}, {})
            if trazo is not None and len(trazo) > 1:
                fig.add_trace(go.Scattermap(lon=trazo["lon"], lat=trazo["lat"], mode="lines", line=dict(width=3, color="#378ADD"),
                                            name="Recorrido", text=[f"{x:%H:%M}" for x in trazo["t"]], hoverinfo="text"))
                fig.add_trace(go.Scattermap(lon=[trazo["lon"].iat[0], trazo["lon"].iat[-1]], lat=[trazo["lat"].iat[0], trazo["lat"].iat[-1]],
                                            mode="markers+text", marker=dict(size=11, color=["#FFFFFF", "#12263F"]),
                                            text=[f"inicio {trazo['t'].iat[0]:%H:%M}", f"fin {trazo['t'].iat[-1]:%H:%M}"],
                                            textposition="top right", textfont=dict(color="#FFFFFF" if satelite else "#1C2430"),
                                            name="Inicio / fin", hoverinfo="skip"))
            for nv, nombre in (("VERDE", "Bajo"), ("AMARILLO", "Alerta"), ("ROJO", "Alto / presente")):
                g = con_gps[con_gps["nivel"] == nv]
                if g.empty:
                    continue
                fig.add_trace(go.Scattermap(lon=g["lon"], lat=g["lat"], mode="markers+text", text=g["numero_arbol"].astype(int).astype(str),
                                            textposition="middle center", textfont=dict(size=9, color="#FFFFFF"),
                                            marker=dict(size=17, color=COLOR_SEM[nv]), name=nombre,
                                            hovertext=[texto_arbol(a) for _, a in g.iterrows()], hoverinfo="text"))
            fig.update_layout(legend=dict(orientation="h", y=0.01, x=0.01, bgcolor="rgba(255,255,255,.85)"))
            st.plotly_chart(fig, width="stretch", config={"scrollZoom": True})
    with m_der:
        ini = str(v.get("hora_inicio") or "")[11:16]
        fin = str(v.get("hora_fin") or "")[11:16]
        dur = ""
        if v.get("hora_inicio") and v.get("hora_fin"):
            mins = (pd.to_datetime(v["hora_fin"]) - pd.to_datetime(v["hora_inicio"])).total_seconds() / 60
            dur = f" · {mins // 60:.0f} h {mins % 60:.0f} min"
        fuera = 0
        if not con_gps.empty and not pol.empty:
            lotes_arb = lotes_de_puntos(con_gps["lon"], con_gps["lat"], pol)
            fuera = int(sum(1 for x in lotes_arb if x != v["ubicacion"]))
        dist_plan = pd.to_numeric(arb.get("dist_plan_m"), errors="coerce").dropna() if "dist_plan_m" in arb.columns else pd.Series(dtype=float)
        meta = r["meta_arboles"] or 0
        cumpl = f" ({r['cumplimiento'] * 100:.0f} %)" if r.get("cumplimiento") else ""
        st.markdown(
            f"<div style='border:1px solid #E3E8EF;border-radius:12px;padding:.6rem .8rem;background:#fff;font-size:.85rem;line-height:1.6'>"
            f"<div style='font-weight:700;font-size:1rem;color:#1F3A5F'>{v['ubicacion']} · {v['fecha']}</div>"
            f"<div style='color:#6B7685'>{v['monitor'] or '—'}{' · ' + ini + '–' + fin if ini else ''}{dur}"
            f"{f' · {km:.2f} km' if trazo is not None else ''} · {v['origen'] or ''}</div>"
            f"<div style='margin-top:.3rem'>🌳 <b>{r['arboles_evaluados']}</b> de {meta} árboles"
            f"{cumpl}"
            f" · 📍 {len(con_gps)} con GPS</div>"
            f"<div style='font-size:1.6rem;font-weight:800;color:{COLOR_SEM[r['sem_acaros']]}'>{r['umbral']:.3f}</div>"
            f"<div style='color:#6B7685;margin-top:-.3rem'>umbral de acción ácaros (alerta {p['acaros_alerta']:g} · aplicación {p['acaros_aplicacion']:g})</div>"
            + "<div style='margin-top:.35rem'>" + chip("Ácaros", r["sem_acaros"]) + chip(f"Diaphorina {r['diaphorina'] * 100:.0f}%", r["sem_diaphorina"])
            + chip(f"Áfidos {r['afidos'] * 100:.0f}%", r["sem_afidos"]) + chip(f"Trips {r['trips'] * 100:.0f}%", r["sem_trips"])
            + chip(f"Antracnosis {r['antracnosis'] * 100:.0f}%" if r["arboles_caida_petalo"] else "Antracnosis: sin pétalo", r["sem_antracnosis"]) + "</div>"
            + (f"<div style='margin-top:.35rem'>🎯 A {dist_plan.mean():.0f} m en promedio del punto planeado"
               f" · {int((dist_plan <= 15).sum())} de {len(dist_plan)} a 15 m o menos</div>" if len(dist_plan) else "")
            + (f"<div style='color:#C62828;font-weight:600'>⚠️ {fuera} árboles capturados fuera del lote</div>" if fuera else "")
            + (f"<div style='color:#6B7685;margin-top:.3rem'><i>{v['observaciones']}</i></div>" if v.get("observaciones") else "")
            + "</div>", unsafe_allow_html=True)
    with st.expander(f"Árboles de la visita ({len(arb)})"):
        cols = ["numero_arbol"] + CONTEOS + SI_NO + [c for c in ("capturado_en", "precision_m", "dist_plan_m", "observaciones") if c in arb.columns]
        st.dataframe(arb[cols].rename(columns=NOMBRES | {"numero_arbol": "Árbol", "capturado_en": "Hora", "precision_m": "GPS ± m",
                                                          "dist_plan_m": "m al punto planeado", "observaciones": "Observación"}),
                     hide_index=True, width="stretch")


def mapa_recorridos(con, cod_finca):
    import plotly.graph_objects as go
    pol = cargar_poligonos(con)
    hoy = date.today()
    c1, c2, c3, c4 = st.columns([1, 1, 1.6, 1])
    desde = c1.date_input("Desde", value=hoy - pd.Timedelta(days=7), format="DD/MM/YYYY", key="rec_desde")
    hasta = c2.date_input("Hasta", value=hoy, format="DD/MM/YYYY", key="rec_hasta")
    rec = leer_sql(con, "SELECT * FROM recorridos WHERE fecha >= ? AND fecha <= ? ORDER BY fecha, dispositivo",
                   (desde.isoformat(), hasta.isoformat()))
    if rec.empty:
        st.info("No hay recorridos en esas fechas. Súbelos en la pestaña «Subir recorridos» (archivos GPX de GPSLogger).")
        return
    disp = c3.multiselect("Celulares", sorted(rec["dispositivo"].unique()), key="rec_disp")
    satelite = c4.toggle("Fondo satelital", value=True, key="rec_sat")
    if disp:
        rec = rec[rec["dispositivo"].isin(disp)]
    if pol.empty:
        st.warning("Carga el mapa de lotes para ver los recorridos sobre los lotes.")
        base = pd.concat([trazo_df(r.trazo, r.inicio)[["lon", "lat"]] for r in rec.itertuples()])
        base["ubicacion"], base["parte"], base["orden"] = "", 0, range(len(base))
        fig = _figura_mapa(base, satelite)
    else:
        fig = _figura_mapa(pol, satelite)
        _dibujar_lotes(fig, pol, {l: "#455A64" for l in pol["ubicacion"].unique()}, {})
    paleta = ["#1565C0", "#C62828", "#6A1B9A", "#EF6C00", "#00838F", "#AD1457", "#283593", "#558B2F"]
    color_disp = {d: paleta[i % len(paleta)] for i, d in enumerate(sorted(rec["dispositivo"].unique()))}
    vistos = set()
    for r in rec.itertuples():
        t = trazo_df(r.trazo, r.inicio)
        fig.add_trace(go.Scattermap(lon=t["lon"], lat=t["lat"], mode="lines", line=dict(width=3, color=color_disp[r.dispositivo]),
                                    name=r.dispositivo, legendgroup=r.dispositivo, showlegend=r.dispositivo not in vistos,
                                    text=[f"{r.dispositivo} · {x:%Y-%m-%d %H:%M}" for x in t["t"]], hoverinfo="text"))
        vistos.add(r.dispositivo)
    st.plotly_chart(fig, width="stretch", config={"scrollZoom": True})

    st.markdown("##### Resumen por día y celular")
    lot = leer_sql(con, f"SELECT * FROM recorrido_lotes WHERE recorrido_id IN ({','.join('?' * len(rec))})", rec["id"].tolist())
    txt = lot.groupby("recorrido_id").apply(
        lambda g: ", ".join(f"{u} {m:.0f} min" for u, m in zip(g["ubicacion"], g["minutos"])), include_groups=False) \
        if not lot.empty else pd.Series(dtype=str)
    tabla = rec[["id", "fecha", "dispositivo", "inicio", "fin", "km"]].copy()
    tabla["horas"] = ((pd.to_datetime(tabla["fin"]) - pd.to_datetime(tabla["inicio"])).dt.total_seconds() / 3600).round(1)
    tabla["inicio"] = pd.to_datetime(tabla["inicio"]).dt.strftime("%H:%M")
    tabla["fin"] = pd.to_datetime(tabla["fin"]).dt.strftime("%H:%M")
    tabla["lotes recorridos"] = tabla["id"].map(txt).fillna("fuera de los lotes")
    st.dataframe(tabla.drop(columns="id"), hide_index=True, width="stretch")
    if st.session_state["rol"] in ("ADMIN", "ASESOR"):
        etq = {r.id: f"{r.fecha} · {r.dispositivo} · {r.km} km" for r in rec.itertuples()}
        borrar = st.selectbox("Eliminar un recorrido subido por error", list(etq), format_func=etq.get, index=None, key="rec_del")
        if borrar and st.button("Eliminar recorrido", key="rec_del_btn"):
            con.execute("DELETE FROM recorrido_lotes WHERE recorrido_id = ?", (borrar,))
            ejecutar(con, "DELETE FROM recorridos WHERE id = ?", (borrar,))
            st.session_state["aviso"] = "Recorrido eliminado."
            st.rerun()


def mapa_subir_gpx(con, cod_finca):
    st.markdown("Sube los archivos **GPX** que graba **GPSLogger** en cada celular (uno por día). "
                "Pon el nombre del celular para saber de quién es cada recorrido.")
    usados = leer_sql(con, "SELECT DISTINCT dispositivo FROM recorridos ORDER BY dispositivo")["dispositivo"].tolist()
    c1, c2 = st.columns(2)
    elegido = c1.selectbox("Celular", usados + ["(nuevo)"], index=len(usados), key="gpx_disp")
    nombre = c2.text_input("Nombre del celular nuevo (ej. CELULAR 1, MONITOR, SUPERVISOR)", key="gpx_nuevo") \
        if elegido == "(nuevo)" else elegido
    v = st.session_state.get("v_gpx", 0)
    archivos = st.file_uploader("Archivos GPX", type=["gpx"], accept_multiple_files=True, key=f"gpx_up_{v}")
    if archivos and st.button("Subir recorridos", key="gpx_btn"):
        nombre = (nombre or "").strip().upper()
        if not nombre:
            st.error("Escribe el nombre del celular.")
            return
        if cargar_poligonos(con).empty:
            st.warning("Ojo: la finca aún no tiene mapa de lotes; se guardan los recorridos pero sin saber en qué lote estuvo.")
        for a in archivos:
            ya = leer_sql(con, "SELECT 1 FROM recorridos WHERE archivo = ? AND dispositivo = ?", (a.name, nombre))
            if not ya.empty:
                st.warning(f"{a.name}: ya estaba subido para {nombre}, no se repite.")
                continue
            try:
                st.success(guardar_recorrido(con, a.getvalue(), nombre, a.name, st.session_state["usuario"]))
            except Exception as e:
                st.error(f"{a.name}: {e}")
        st.session_state["v_gpx"] = v + 1


def mapa_cargar_kmz(con, cod_finca):
    st.markdown("Sube el mapa de los lotes exportado de **Google Earth** (KMZ o KML). "
                "Luego indica a qué lote de la app corresponde cada polígono.")
    up = st.file_uploader("Mapa de lotes (.kmz o .kml)", type=["kmz", "kml"], key="kmz_up")
    if not up:
        actual = cargar_poligonos(con)
        if not actual.empty:
            st.caption(f"Mapa actual: {actual['ubicacion'].nunique()} lotes con su forma.")
        return
    try:
        pol = leer_kmz(up)
    except Exception as e:
        st.error(f"No pude leer el archivo: {e}")
        return
    ub = config_finca(cod_finca)["ubicaciones"]["ubicacion"].tolist()
    nombres = list(dict.fromkeys(pol["nombre"]))
    st.caption(f"El archivo trae {len(nombres)} polígonos.")
    equivalencias = {}
    import re
    norm = lambda x: re.sub(r"0+(\d)", r"\1", sin_tildes(x).replace(" ", "").replace("-", "").replace("_", ""))
    for n in nombres:
        g = pol[pol["nombre"] == n]
        sugerido = next((u for u in ub if norm(u) == norm(n)), "")
        c1, c2 = st.columns([2, 2])
        c1.markdown(f"**{n or '(sin nombre)'}** · {area_ha(g[g['parte'] == g['parte'].min()]):.2f} ha")
        equivalencias[n] = c2.selectbox("Lote en la app", [""] + ub, index=([""] + ub).index(sugerido),
                                        key=f"kmz_eq_{n}", label_visibility="collapsed",
                                        format_func=lambda x: x or "— no usar —")
    if st.button("💾 Guardar mapa", key="kmz_btn"):
        try:
            st.success(guardar_poligonos(con, pol, equivalencias))
        except Exception as e:
            st.error(str(e))


# ======================================================================
# Programa principal
# ======================================================================
if "usuario" not in st.session_state:
    pantalla_login()
    st.stop()

rol = st.session_state["rol"]
fincas = fincas_del_usuario()
# Sin barra lateral: usuario, finca y Salir van en un recuadro pequeño a la derecha, debajo del cabezote
st.markdown("""<style>
  [data-testid="stSidebar"], [data-testid="stSidebarCollapsedControl"], [data-testid="stExpandSidebarButton"] {display:none}
  .st-key-fila_usuario {margin-top:-3.35rem; margin-right:.7rem; position:relative; z-index:5; pointer-events:none}
  .st-key-caja_usuario {background:rgba(255,255,255,.88); backdrop-filter:blur(6px); border:1px solid rgba(255,255,255,.6);
                        border-radius:10px; padding:.25rem .5rem; pointer-events:auto; box-shadow:0 2px 10px rgba(0,0,0,.15)}
  .st-key-caja_usuario [data-testid="stHorizontalBlock"] {align-items:center; gap:.5rem}
  .st-key-caja_usuario .stButton button {min-height:1.9rem; padding:.1rem .7rem}
  .st-key-caja_usuario div[data-baseweb="select"] > div {min-height:1.9rem}
</style>""", unsafe_allow_html=True)
if fincas.empty and rol != "ADMIN":
    st.warning("No tienes fincas asignadas.")
    if st.button("Salir"):
        st.session_state.clear()
        st.rerun()
    st.stop()
etiquetas = {r.cod_finca: f"{r.cod_finca} · {r.nombre}" for r in fincas.itertuples()}
if etiquetas and st.session_state.get("finca_sel") not in etiquetas:
    st.session_state["finca_sel"] = list(etiquetas)[0]
cod_finca = st.session_state.get("finca_sel") if etiquetas else None

if cod_finca is not None and cod_finca in st.secrets.get("fincas", {}):
    cabezote(cod_finca, fincas.set_index("cod_finca").loc[cod_finca, "nombre"])

# El recuadro de usuario se sube y queda encima del cabezote, abajo a la derecha (no gasta una línea propia)
izq, der = st.container(key="fila_usuario").columns([1.75, 1.25], vertical_alignment="center")
with der.container(key="caja_usuario"):
    u1, u2, u3 = st.columns([1.25, 1.6, .55], vertical_alignment="center")
    u1.markdown(f"<div style='line-height:1.15'><div style='font-size:.8rem;font-weight:700;color:{VERDE}'>"
                f"👤 {st.session_state['nombre'].title()}</div>"
                f"<div style='font-size:.68rem;color:#6B7685;letter-spacing:.08em'>{rol}</div></div>",
                unsafe_allow_html=True)
    if etiquetas:
        u2.selectbox("Finca", list(etiquetas), format_func=etiquetas.get, key="finca_sel", label_visibility="collapsed")
    if u3.button("Salir", key="btn_salir", width="stretch"):
        st.session_state.clear()
        st.rerun()
if "aviso" in st.session_state:
    st.toast(st.session_state.pop("aviso"))

# Aún no hay fincas cargadas: el administrador empieza por Administración
if cod_finca is None:
    st.info("Bienvenido. Carga el Catálogo Maestro y la primera finca para empezar.")
    pantalla_admin(None)
    st.stop()

if cod_finca not in st.secrets.get("fincas", {}):
    st.error(f"La finca {cod_finca} no tiene su base configurada en los Secrets.")
    st.stop()

# Qué ve cada rol
PESTANAS = {
    "ADMIN": ["Captura de Campo", "Monitoreo Cítricos", "Mapa", "Compras", "Nómina y Alimentación", "Costos",
              "Personal", "Inicio"],
    "ASESOR": ["Captura de Campo", "Monitoreo Cítricos", "Mapa", "Compras", "Nómina y Alimentación", "Costos",
               "Personal", "Inicio"],
    "SUPERVISOR": ["Captura de Campo", "Monitoreo Cítricos", "Mapa", "Compras"],
    "DUENO": ["Inicio", "Monitoreo Cítricos", "Mapa", "Costos"],
}
def pantalla_inicio_completa(cod_finca):
    """Inicio: para el administrador junta el resumen de la finca y la Administración."""
    if st.session_state["rol"] != "ADMIN":
        pantalla_inicio(cod_finca)
        return
    t1, t2 = st.tabs(["Resumen de la finca", "Administración"])
    with t1:
        pantalla_inicio(cod_finca)
    with t2:
        pantalla_admin(cod_finca)


PANTALLAS = {"Mapa": pantalla_mapa, "Monitoreo Cítricos": pantalla_citricos, "Inicio": pantalla_inicio_completa, "Captura de Campo": pantalla_captura, "Compras": pantalla_compras,
             "Nómina y Alimentación": pantalla_nomina, "Costos": pantalla_costos,
             "Personal": pantalla_personal, "Administración": pantalla_admin}
nombres = PESTANAS.get(rol, ["Inicio"])
if lotes_citricos(cod_finca).empty:   # la pestaña de cítricos solo aparece en fincas con lotes de cítricos
    nombres = [n for n in nombres if n != "Monitoreo Cítricos"]
for nombre, pestana in zip(nombres, st.tabs(nombres)):
    with pestana:
        PANTALLAS[nombre](cod_finca)

# -*- coding: utf-8 -*-
"""
AGRAMORI — App multifinca (versión 0.1: inicio de sesión, selector de finca y Captura de Campo)

Para correrla en tu PC (desde la carpeta Aplicacion_Agramori):
    streamlit run app.py
"""
from datetime import date, datetime, time as hora

import pandas as pd
import streamlit as st

from db import conectar_desde_secretos, ejecutar, leer_sql, nativo
from esquema import TABLAS_CATALOGO, TABLAS_CONTROL, TABLAS_FINCA, crear_tablas
from cargar_bases import cargar_catalogo, cargar_finca, guardar_usuario
import math

from citricos import (CONTEOS, NOMBRES, OPCIONES_MUESTREO, PARAMETROS, SI_NO, TABLAS_CITRICOS, calcular_visita,
                      guardar_visita, importar_jp_citrus, parametros_finca, parametros_lote, resumen_visitas)
from costos import calcular_costos_mes, personas_sin_nomina, rango_mes
from mapas import (TABLAS_MAPAS, area_ha, cargar_poligonos, guardar_poligonos, guardar_recorrido, leer_kmz,
                   trazo_df)
from reglas import actividades_permitidas, clave_correcta, resolver_costeo, sin_tildes

st.set_page_config(page_title="AGRAMORI", page_icon="🌱", layout="wide")

VERDE, ROJO = "#1B5E20", "#C62828"
# Cada vez que se agregan tablas nuevas se sube este número: así cada sesión abierta las crea
# (antes, una sesión abierta antes de la actualización no creaba las tablas nuevas).
VERSION_ESQUEMA = "0.4"
st.markdown(
    f"""<style>
    .st-key-guardar_dia button, .st-key-agregar_bloque button {{background:{VERDE};color:white;border:0}}
    .st-key-quitar_bloque button {{background:{ROJO};color:white;border:0}}
    </style>""",
    unsafe_allow_html=True,
)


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


def pantalla_login():
    if leer_sql(con_control(), "SELECT COUNT(*) AS n FROM usuarios")["n"][0] == 0:
        pantalla_primer_admin()
        return
    st.markdown(f"<h1 style='color:{VERDE};margin-bottom:0'>🌱 AGRAMORI</h1>"
                "<p style='color:#555'>Gestión de fincas: labores, costos e inventario</p>", unsafe_allow_html=True)
    with st.form("login"):
        usuario = st.text_input("Usuario").strip().lower()
        clave = st.text_input("Clave", type="password")
        entrar = st.form_submit_button("Entrar")
    if entrar:
        df = leer_sql(con_control(), "SELECT * FROM usuarios WHERE usuario = ? AND activo = 1", (usuario,))
        if df.empty or not clave_correcta(clave, df["sal"][0], df["clave_hash"][0]):
            st.error("Usuario o clave incorrectos.")
            return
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
# Pantalla: Captura de Campo (igual idea que AGROKAHAI: fecha + persona, varios bloques, guardar)
# ======================================================================
def k(nombre):
    """Claves 'dinámicas': al sumar el contador, Streamlit dibuja los campos en blanco."""
    return f"{nombre}_{st.session_state.get('v_bloque', 0)}"


def pantalla_captura(cod_finca):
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

    c1, c2 = st.columns(2)
    fecha = c1.date_input("Fecha", value=date.today(), format="DD/MM/YYYY", key="cap_fecha")
    v_p = st.session_state.get("v_persona", 0)
    persona = c2.selectbox("Persona", personal["nombre"], index=None, placeholder="Escribe para buscar…",
                           key=f"cap_persona_{v_p}")

    st.markdown("##### Agregar actividad")
    ubic = cfg["ubicaciones"]
    etiquetas_ubic = {r.ubicacion: f"{r.ubicacion}  ·  {r.area}" + (f"  ·  {r.cultivo}" if r.cultivo else "")
                      for r in ubic.itertuples()}
    a1, a2 = st.columns([1, 2])
    u_sel = a1.selectbox("Ubicación", list(etiquetas_ubic), format_func=etiquetas_ubic.get, index=None,
                         placeholder="Lote o instalación", key=k("ubic"))
    if u_sel is None:
        a2.selectbox("Actividad", [], placeholder="Primero escoge la ubicación", key=k("act_vacia"))
        _mostrar_bloques_y_guardar(con, cod_finca, fecha, persona, personal)
        return

    fila_u = ubic[ubic["ubicacion"] == u_sel].iloc[0]
    permitidas = actividades_permitidas(cat["actividades"], cat["matriz"], cfg["activas"], fila_u)
    opciones = {int(r.cod): f"{int(r.cod)}-{r.actividad}" for r in permitidas.itertuples()}
    cod = a2.selectbox("Actividad", list(opciones), format_func=opciones.get, index=None,
                       placeholder="Escribe el número o el nombre", key=k("act"))
    if cod is None:
        _mostrar_bloques_y_guardar(con, cod_finca, fecha, persona, personal)
        return

    act = permitidas[permitidas["cod"] == cod].iloc[0]
    area_fila = cat["areas"][cat["areas"]["area"] == fila_u["area"]].iloc[0]
    ceco, rubro, descripcion = resolver_costeo(act["rubro"], area_fila)
    st.caption(f"Se costea en: **{ceco} → {rubro} → {u_sel}**  ·  Tipo: {act['tipo_registro']}"
               + (f"  ·  Registrar: {act['dato_extra']}" if act["dato_extra"] else ""))

    b1, b2, b3, b4 = st.columns(4)
    h_ent = b1.time_input("Hora entrada", value=hora(7, 0), step=900, key=k("hent"))
    h_sal = b2.time_input("Hora salida", value=hora(15, 0), step=900, key=k("hsal"))
    cantidad = b3.number_input(f"Cantidad ({act['unidad'] or 'unidad'})", min_value=0.0, step=1.0, key=k("cant"))
    equipo = b4.selectbox("Equipo", [""] + cfg["equipos"], key=k("eq"))

    objetivo = ""
    if act["tipo_registro"] in ("APLICACIÓN", "MONITOREO"):
        cult_u = set(str(fila_u["cultivo_cod"] or "").split(",")) - {""}
        obj = cat["objetivos"]
        if cult_u:
            obj = obj[obj["cultivos"].apply(lambda c: c == "TODOS" or bool(cult_u & set(c.split(","))))]
        objetivo = st.selectbox("Objetivo (plaga o enfermedad)", [""] + obj["nombre_comun"].tolist(), key=k("obj")) or ""

    p1, p2, p3 = st.columns([2, 1, 1])
    producto = p1.text_input("Producto consumido (si aplica)", key=k("prod")).strip().upper()
    cant_prod = p2.number_input("Cantidad del producto", min_value=0.0, step=0.1, key=k("cprod"))
    unidad_prod = p3.selectbox("Unidad del producto", [""] + cat["unidades"]["cod"].tolist(), key=k("uprod"))
    observacion = st.text_input("Observación", key=k("obs"))

    horas = (datetime.combine(fecha, h_sal) - datetime.combine(fecha, h_ent)).total_seconds() / 3600
    if st.button("➕ Agregar esta actividad", key="agregar_bloque"):
        if horas <= 0:
            st.error("La hora de salida debe ser mayor que la de entrada.")
        else:
            st.session_state["bloques"].append({
                "cod": int(cod), "actividad": act["actividad"], "ubicacion": u_sel, "area": fila_u["area"],
                "ceco": ceco, "rubro": rubro, "descripcion": descripcion,
                "hora_entrada": h_ent.strftime("%H:%M"), "hora_salida": h_sal.strftime("%H:%M"),
                "horas": round(horas, 2), "equipo_1": equipo, "cantidad": cantidad or None,
                "unidad": act["unidad"], "producto": producto or None, "cant_producto": cant_prod or None,
                "unidad_producto": unidad_prod or None, "objetivo": objetivo or None, "observacion": observacion,
            })
            st.session_state["v_bloque"] = st.session_state.get("v_bloque", 0) + 1
            st.rerun()
    _mostrar_bloques_y_guardar(con, cod_finca, fecha, persona, personal)


def _mostrar_bloques_y_guardar(con, cod_finca, fecha, persona, personal):
    bloques = st.session_state.get("bloques", [])
    if bloques:
        st.markdown("##### Actividades del día por guardar")
        vista = pd.DataFrame(bloques)[["ceco", "rubro", "ubicacion", "cod", "actividad", "hora_entrada",
                                       "hora_salida", "horas", "cantidad", "producto", "objetivo"]]
        st.dataframe(vista, hide_index=True, width="stretch")
        st.caption(f"Total del día: {vista['horas'].sum():.2f} horas")
        g1, g2 = st.columns([1, 1])
        if g2.button("Quitar la última", key="quitar_bloque"):
            bloques.pop()
            st.rerun()
        if g1.button("💾 Guardar día completo", key="guardar_dia"):
            if persona is None:
                st.error("Escoge la persona antes de guardar.")
                return
            pid = int(personal.loc[personal["nombre"] == persona, "persona_id"].iloc[0])
            ahora = datetime.now().isoformat(timespec="seconds")
            for b in bloques:
                ejecutar(con, """INSERT INTO registros (fecha, persona_id, cod, actividad, ubicacion, area, ceco, rubro,
                                 descripcion, hora_entrada, hora_salida, horas, equipo_1, cantidad, unidad, producto,
                                 cant_producto, unidad_producto, objetivo, observacion, origen, usuario, creado_en)
                                 VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,'PC',?,?)""",
                         [nativo(v) for v in (fecha.isoformat(), pid, b["cod"], b["actividad"], b["ubicacion"],
                          b["area"], b["ceco"], b["rubro"], b["descripcion"], b["hora_entrada"], b["hora_salida"],
                          b["horas"], b["equipo_1"], b["cantidad"], b["unidad"], b["producto"], b["cant_producto"],
                          b["unidad_producto"], b["objetivo"], b["observacion"], st.session_state["usuario"], ahora)])
            st.session_state["bloques"] = []
            st.session_state["v_persona"] = st.session_state.get("v_persona", 0) + 1  # deja la fecha, limpia la persona
            st.session_state["v_bloque"] = st.session_state.get("v_bloque", 0) + 1
            st.session_state["aviso"] = f"✅ Guardado: {len(bloques)} actividades de {persona}."
            st.rerun()

    st.divider()
    st.markdown("##### Registros guardados del día")
    del_dia = leer_sql(con, """SELECT r.registro_id, r.ceco, r.rubro, r.ubicacion, r.cod, r.actividad, p.nombre,
                                      r.horas, r.cantidad, r.producto, r.objetivo, r.observacion
                               FROM registros r JOIN personal p ON p.persona_id = r.persona_id
                               WHERE r.fecha = ? ORDER BY r.ceco, r.rubro, r.ubicacion, r.cod, p.nombre""",
                       (fecha.isoformat(),))
    if del_dia.empty:
        st.caption("Todavía no hay registros para esta fecha.")
    else:
        st.dataframe(del_dia, hide_index=True, width="stretch")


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
    c1, c2 = st.columns(2)
    mercado = c1.number_input("Valor del mercado (víveres, carne, verduras) $", min_value=0.0, step=10000.0,
                              value=float(ali["valor_mercado"][0]) if not ali.empty else 0.0, key=f"merc_{anio}_{mes}")
    comidas = c2.number_input("Número de comidas servidas", min_value=0, step=1,
                              value=int(ali["n_comidas"][0] or 0) if not ali.empty else 0, key=f"com_{anio}_{mes}")
    ini, fin = rango_mes(anio, mes)
    cocina = leer_sql(con, "SELECT COALESCE(SUM(horas),0) AS h FROM registros WHERE cod = 8 AND fecha >= ? AND fecha < ?",
                      (ini, fin))["h"][0]
    if comidas:
        st.caption(f"Valor del mercado por comida: $ {mercado / comidas:,.0f}".replace(",", ".")
                   + f"  ·  Horas de cocina registradas: {cocina:.1f} (su costo entra por nómina)")
    if st.button("💾 Guardar alimentación", key="guardar_ali"):
        ejecutar(con, "INSERT OR REPLACE INTO alimentacion_mes (anio, mes, valor_mercado, n_comidas, valor_por_comida) "
                      "VALUES (?,?,?,?,?)", (anio, mes, mercado, int(comidas), (mercado / comidas) if comidas else None))
        st.success("Alimentación guardada.")


# ======================================================================
# Pantalla: Compras
# ======================================================================
def pantalla_compras(cod_finca):
    con = con_finca(cod_finca)
    cat = catalogo()
    productos = leer_sql(con, "SELECT producto, unidad FROM productos ORDER BY producto")
    v = st.session_state.get("v_compra", 0)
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
            COALESCE((SELECT SUM(cant_producto) FROM registros r WHERE r.producto = p.producto), 0) AS consumido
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
def pantalla_admin(cod_finca):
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


def pantalla_citricos(cod_finca):
    con = con_finca(cod_finca)
    lotes = lotes_citricos(cod_finca)
    if lotes.empty:
        st.info("Esta finca no tiene lotes de cítricos. En la plantilla, pon CÍTRICOS, NARANJA o LIMÓN en la columna CULTIVO.")
        return
    rol = st.session_state["rol"]
    nombres = ["Tablero"]
    if rol in ("ADMIN", "ASESOR", "SUPERVISOR"):
        nombres.append("Nueva visita")
    if rol in ("ADMIN", "ASESOR"):
        nombres += ["Parámetros", "Visitas guardadas"]
    if rol == "ADMIN":
        nombres.append("Importar histórico")
    sub = st.tabs(nombres)
    pantallas = {"Tablero": cit_tablero, "Nueva visita": cit_nueva_visita, "Parámetros": cit_parametros,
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
    c1, c2, c3, c4 = st.columns(4)
    lote = c1.selectbox("Lote", lotes["ubicacion"].tolist(), index=None, key=f"cit_lote_{v}")
    fecha = c2.date_input("Fecha", value=date.today(), format="DD/MM/YYYY", key=f"cit_fecha_{v}")
    if not lote:
        st.caption("Escoge el lote para empezar.")
        return
    base = parametros_lote(con, lote)
    pct = c3.selectbox("% de muestreo", OPCIONES_MUESTREO, index=OPCIONES_MUESTREO.index(base["pct_muestreo"])
                       if base["pct_muestreo"] in OPCIONES_MUESTREO else 4, format_func=lambda x: f"{x * 100:g}%",
                       key=f"cit_pct_{v}")
    personal = leer_sql(con, "SELECT nombre FROM personal WHERE activo = 1 ORDER BY nombre")["nombre"].tolist()
    monitor = c4.selectbox("Monitor", personal, index=None, key=f"cit_mon_{v}") if personal else \
        c4.text_input("Monitor", key=f"cit_mon_{v}").upper()
    p = parametros_lote(con, lote, pct)
    meta = math.ceil(p["arboles_lote"] * pct - 1e-9) if p["arboles_lote"] else 20
    st.caption(f"Árboles en el lote: {p['arboles_lote']}  ·  Meta: **{meta} árboles**  ·  "
               f"Frutos por árbol: {p['frutos_por_arbol']:g}  ·  Factor lupa: {p['factor_lupa']:g}")
    st.markdown("Ácaros: **AB** = blanco, **AT** = tostador, contados por tamaño de fruto. Marca las casillas con presencia.")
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
ESCALA = [(0.0, "#E8F5E9"), (0.5, "#66BB6A"), (1.0, "#1B5E20")]


def _figura_mapa(pol, satelite, alto=560):
    import plotly.graph_objects as go
    fig = go.Figure()
    lon0, lat0 = pol["lon"].mean(), pol["lat"].mean()
    ext = max(pol["lon"].max() - pol["lon"].min(), pol["lat"].max() - pol["lat"].min(), 1e-4)
    zoom = max(min(15.8 - math.log2(ext / 0.004), 18), 10)
    capas = [dict(below="traces", sourcetype="raster", source=[SATELITE])] if satelite else []
    fig.update_layout(map=dict(style="white-bg", center=dict(lon=lon0, lat=lat0), zoom=zoom, layers=capas),
                      height=alto, margin=dict(l=0, r=0, t=0, b=0), legend=dict(orientation="h", y=0.01, x=0.01,
                                                                              bgcolor="rgba(255,255,255,.8)"))
    return fig


def _color_valor(v, vmin, vmax):
    if v is None or pd.isna(v):
        return "#BDBDBD"
    f = 0.0 if vmax <= vmin else (v - vmin) / (vmax - vmin)
    # verde claro → verde oscuro
    a, b = (232, 245, 233), (27, 94, 32)
    return "#%02X%02X%02X" % tuple(int(a[k] + (b[k] - a[k]) * f) for k in range(3))


def _dibujar_lotes(fig, pol, colores, textos):
    import plotly.graph_objects as go
    for (lote, parte), g in pol.groupby(["ubicacion", "parte"]):
        g = g.sort_values("orden")
        c = colores.get(lote, "#BDBDBD")
        fig.add_trace(go.Scattermap(lon=g["lon"], lat=g["lat"], fill="toself", mode="lines", fillcolor=c + "B3",
                                    line=dict(color="#263238", width=1.5), name=lote, showlegend=False,
                                    text=textos.get(lote, lote), hoverinfo="text"))
    cen = pol.groupby("ubicacion")[["lon", "lat"]].mean().reset_index()
    fig.add_trace(go.Scattermap(lon=cen["lon"], lat=cen["lat"], mode="text", text=cen["ubicacion"],
                                textfont=dict(size=12, color="#111"), hoverinfo="skip", showlegend=False))


def pantalla_mapa(cod_finca):
    con = con_finca(cod_finca)
    rol = st.session_state["rol"]
    nombres = ["Lotes", "Recorridos"]
    if rol in ("ADMIN", "ASESOR", "SUPERVISOR"):
        nombres.append("Subir recorridos")
    if rol in ("ADMIN", "ASESOR"):
        nombres.append("Cargar mapa de lotes")
    pant = {"Lotes": mapa_lotes, "Recorridos": mapa_recorridos, "Subir recorridos": mapa_subir_gpx,
            "Cargar mapa de lotes": mapa_cargar_kmz}
    for n, t in zip(nombres, st.tabs(nombres)):
        with t:
            pant[n](con, cod_finca)


def mapa_lotes(con, cod_finca):
    pol = cargar_poligonos(con)
    if pol.empty:
        st.info("Esta finca todavía no tiene el mapa de sus lotes. Cárgalo en la pestaña «Cargar mapa de lotes» (KMZ o KML de Google Earth).")
        return
    cat = catalogo()
    c1, c2, c3, c4 = st.columns([1.3, 1, 1, 1.4])
    opciones = ["Costo del mes", "Horas de una labor", "Días desde una labor"]
    if not lotes_citricos(cod_finca).empty:
        opciones.append("Semáforo ácaros (cítricos)")
    ver = c1.selectbox("Colorear lotes por", opciones, key="mapa_ver")
    hoy = date.today()
    desde = c2.date_input("Desde", value=hoy.replace(day=1), format="DD/MM/YYYY", key="mapa_desde")
    hasta = c3.date_input("Hasta", value=hoy, format="DD/MM/YYYY", key="mapa_hasta")
    satelite = c4.toggle("Fondo satelital", value=False, key="mapa_sat")
    reg = leer_sql(con, """SELECT r.fecha, r.ubicacion, r.cod, r.actividad, r.rubro, r.horas, r.cantidad, r.unidad,
                                  r.producto, r.cant_producto, r.objetivo, p.nombre AS persona
                           FROM registros r LEFT JOIN personal p ON p.persona_id = r.persona_id
                           WHERE r.fecha >= ? AND r.fecha <= ?""", (desde.isoformat(), hasta.isoformat()))
    colores, valores, leyenda = {}, {}, ""
    lotes = sorted(pol["ubicacion"].unique())
    if ver in ("Horas de una labor", "Días desde una labor"):
        acts = cat["actividades"].sort_values("cod")
        etiq = {int(r.cod): f"{int(r.cod)}-{r.actividad}" for r in acts.itertuples()}
        cod = st.selectbox("Labor", list(etiq), format_func=etiq.get, key="mapa_labor",
                           index=list(etiq).index(41) if 41 in etiq else 0)
        if ver == "Horas de una labor":
            h = reg[reg["cod"] == cod].groupby("ubicacion")["horas"].sum()
            valores = {l: float(h.get(l, 0)) for l in lotes}
            vmax = max(valores.values()) if valores else 0
            colores = {l: (_color_valor(v, 0, vmax) if v > 0 else "#EEEEEE") for l, v in valores.items()}
            leyenda = "Verde más oscuro = más horas en el periodo. Gris = no se hizo la labor."
            textos = {l: f"{l}<br>{etiq[cod]}: {v:.1f} h" for l, v in valores.items()}
        else:
            ult = leer_sql(con, "SELECT ubicacion, MAX(fecha) AS f FROM registros WHERE cod = ? GROUP BY ubicacion", (cod,))
            dias = {r.ubicacion: (hoy - pd.to_datetime(r.f).date()).days for r in ult.itertuples()}
            colores = {l: ("#2E7D32" if dias.get(l, 999) <= 15 else "#F9A825" if dias.get(l, 999) <= 30 else "#C62828")
                       for l in lotes}
            leyenda = "Verde: hecha hace 15 días o menos · Amarillo: 16 a 30 días · Rojo: más de 30 días o nunca."
            textos = {l: f"{l}<br>{etiq[cod]}: " + (f"hace {dias[l]} días" if l in dias else "nunca") for l in lotes}
    elif ver == "Costo del mes":
        df = calcular_costos_mes(con, desde.year, desde.month)
        cst = df.groupby("ubicacion")["total"].sum() if not df.empty else pd.Series(dtype=float)
        ub = config_finca(cod_finca)["ubicaciones"].set_index("ubicacion")
        valores = {l: float(cst.get(l, 0)) for l in lotes}
        vmax = max(valores.values()) if valores else 0
        colores = {l: (_color_valor(v, 0, vmax) if v > 0 else "#EEEEEE") for l, v in valores.items()}
        leyenda = f"Costo de {MESES[desde.month - 1]} {desde.year} (mes de la fecha «Desde»). Más oscuro = más costo."
        textos = {}
        for l, v in valores.items():
            pl = pd.to_numeric(ub["n_plantas"].get(l), errors="coerce") if l in ub.index else None
            textos[l] = f"{l}<br>{pesos(v)}" + (f"<br>{pesos(v / pl)} por planta" if pl and pl > 0 else "")
    else:
        res = resumen_visitas(con, None, hasta.isoformat())
        ult = res.sort_values("fecha").groupby("ubicacion").tail(1).set_index("ubicacion") if not res.empty else pd.DataFrame()
        colores = {l: COLOR_SEM.get(ult["sem_acaros"].get(l), "#BDBDBD") if not ult.empty else "#BDBDBD" for l in lotes}
        leyenda = "Semáforo de ácaros de la última visita de monitoreo. Gris = sin visitas."
        textos = {l: (f"{l}<br>Última visita {ult.loc[l, 'fecha']}<br>Umbral {ult.loc[l, 'umbral']:.2f} ({ult.loc[l, 'sem_acaros']})"
                      if not ult.empty and l in ult.index else f"{l}<br>sin visitas") for l in lotes}

    fig = _figura_mapa(pol, satelite)
    _dibujar_lotes(fig, pol, colores, textos)
    st.plotly_chart(fig, width="stretch", config={"scrollZoom": True})
    st.caption(leyenda + "  Pasa el cursor (o toca en el celular) sobre un lote para ver su dato.")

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
                                                                   "unidad", "producto", "cant_producto", "objetivo"]],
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
    satelite = c4.toggle("Fondo satelital", value=False, key="rec_sat")
    if disp:
        rec = rec[rec["dispositivo"].isin(disp)]
    if pol.empty:
        st.warning("Carga el mapa de lotes para ver los recorridos sobre los lotes.")
        base = pd.concat([trazo_df(r.trazo, r.inicio)[["lon", "lat"]] for r in rec.itertuples()])
        base["ubicacion"], base["parte"], base["orden"] = "", 0, range(len(base))
        fig = _figura_mapa(base, satelite)
    else:
        fig = _figura_mapa(pol, satelite)
        _dibujar_lotes(fig, pol, {l: "#C8E6C9" for l in pol["ubicacion"].unique()}, {})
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
with st.sidebar:
    st.markdown(f"<h2 style='color:{VERDE};margin:0'>🌱 AGRAMORI</h2>", unsafe_allow_html=True)
    st.caption(f"{st.session_state['nombre']} · {rol}")
    if fincas.empty and rol != "ADMIN":
        st.warning("No tienes fincas asignadas.")
        st.stop()
    etiquetas = {r.cod_finca: f"{r.cod_finca} · {r.nombre}" for r in fincas.itertuples()}
    cod_finca = st.selectbox("Finca", list(etiquetas), format_func=etiquetas.get) if etiquetas else None
    if st.button("Salir"):
        st.session_state.clear()
        st.rerun()

# Aún no hay fincas cargadas: el administrador empieza por Administración
if cod_finca is None:
    st.info("Bienvenido. Carga el Catálogo Maestro y la primera finca para empezar.")
    pantalla_admin(None)
    st.stop()

if cod_finca not in st.secrets.get("fincas", {}):
    st.error(f"La finca {cod_finca} no tiene su base configurada en los Secrets.")
    st.stop()

st.markdown(f"### {etiquetas[cod_finca]}")
if "aviso" in st.session_state:
    st.success(st.session_state.pop("aviso"))
# Qué ve cada rol
PESTANAS = {
    "ADMIN": ["Inicio", "Captura de Campo", "Monitoreo Cítricos", "Mapa", "Compras", "Nómina y Alimentación", "Costos",
              "Personal"],
    "ASESOR": ["Inicio", "Captura de Campo", "Monitoreo Cítricos", "Mapa", "Compras", "Nómina y Alimentación", "Costos",
               "Personal"],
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

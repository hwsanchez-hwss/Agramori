# -*- coding: utf-8 -*-
"""
cargar_bases.py  —  Prepara las bases de AGRAMORI desde los Excel.

Se corre en tu PC, desde la carpeta Aplicacion_Agramori, con cmd:

  1) Catálogo maestro (una sola vez, y cada vez que lo cambies):
       python cargar_bases.py catalogo Catalogo_Maestro_v1.xlsx

  2) Una finca (desde su plantilla diligenciada):
       python cargar_bases.py finca F01 Finca_La_Isabela_v4.xlsx

  3) Un usuario (te pide la clave sin mostrarla):
       python cargar_bases.py usuario wal "WAL SANCHEZ" ADMIN
       python cargar_bases.py usuario paulina_sup "SUPERVISOR PAULINA" SUPERVISOR F02
     Roles: ADMIN (ve todas), ASESOR, SUPERVISOR, DUENO. Después del rol van las fincas.

Lee las direcciones y claves de .streamlit/secrets.toml (las mismas que usa la app).
Recargar una finca reemplaza su configuración (perfil, actividades, ubicaciones),
pero NUNCA toca sus registros de campo, nómina ni compras.
"""
import getpass
import sys
import tomllib
from pathlib import Path

import pandas as pd

from db import conectar_desde_secretos, ejecutar, leer_sql, reemplazar_tabla
from esquema import TABLAS_CATALOGO, TABLAS_CONTROL, TABLAS_FINCA, crear_tablas
from reglas import actividad_sugerida, cultivo_a_codigos, huella_clave, huella_movil

AREAS_MATRIZ = ["LOTE", "VIVERO", "ACOPIO", "PLANTA", "TALLER", "ALMACEN", "CASINO",
                "CAMPAMENTO", "OFICINA", "INFRAESTRUCTURA", "COMERCIAL"]


def leer_secretos():
    ruta = Path(".streamlit/secrets.toml")
    if not ruta.exists():
        sys.exit("No encuentro .streamlit/secrets.toml. Copia secrets.toml.ejemplo y llénalo.")
    with open(ruta, "rb") as f:
        return tomllib.load(f)


def texto(v):
    return "" if v is None or (isinstance(v, float) and pd.isna(v)) else str(v).strip()


# ----------------------------------------------------------------------
def cargar_catalogo(secretos, archivo):
    con = conectar_desde_secretos(secretos, "catalogo")
    crear_tablas(con, TABLAS_CATALOGO)
    x = pd.ExcelFile(archivo)

    a = pd.read_excel(x, "ACTIVIDADES")
    act = pd.DataFrame({
        "cod": a["COD"].astype(int), "actividad": a["ACTIVIDAD"], "grupo": a["GRUPO"],
        "tipo_registro": a["TIPO_REGISTRO"], "cultivos": a["CULTIVOS"].fillna("TODOS"),
        "requiere": a["REQUIERE"].fillna(""), "unidad": a["UNIDAD"].fillna(""),
        "dato_extra": a["DATO EXTRA A REGISTRAR"].fillna(""),
        "frecuencia": a["FRECUENCIA / CRITERIO DE REFERENCIA"].fillna(""),
        "fuente": a["FUENTE"].fillna(""), "sinonimos": a["SINÓNIMOS (voz)"].fillna(""),
    })
    reemplazar_tabla(con, act, "actividades")

    m = pd.read_excel(x, "MATRIZ")
    largo = m.melt(id_vars=["COD"], value_vars=AREAS_MATRIZ, var_name="area", value_name="rubro")
    largo = largo[largo["rubro"].notna() & (largo["rubro"].astype(str).str.strip() != "")]
    largo = largo.rename(columns={"COD": "cod"})[["cod", "area", "rubro"]]
    largo["cod"] = largo["cod"].astype(int)
    reemplazar_tabla(con, largo, "matriz")

    ar = pd.read_excel(x, "AREAS")
    reemplazar_tabla(con, pd.DataFrame({
        "area": ar["ÁREA"], "ceco": ar["CENTRO DE COSTO"],
        "rubro_defecto": ar["RUBRO"].replace("(según la actividad)", ""),
        "descripcion": ar["DESCRIPCIÓN"], "ejemplos": ar["EJEMPLOS"]}), "areas")

    r = pd.read_excel(x, "RUBROS")
    reemplazar_tabla(con, pd.DataFrame({"rubro": r.iloc[:, 0], "regla_divisor": r.iloc[:, 1]}), "rubros")
    c = pd.read_excel(x, "CULTIVOS")
    reemplazar_tabla(con, pd.DataFrame({"cod": c["COD"], "cultivo": c["CULTIVO"]}), "cultivos")
    p = pd.read_excel(x, "PERFIL_FINCA")
    reemplazar_tabla(con, pd.DataFrame({"cod": p.iloc[:, 0], "pregunta": p.iloc[:, 1]}), "perfil_preguntas")
    o = pd.read_excel(x, "OBJETIVOS_FITO")
    o.columns = ["cod", "nombre_comun", "nombre_cientifico", "tipo", "cultivos", "estatus",
                 "actividades", "metodo", "umbral", "fuente"]
    reemplazar_tabla(con, o.astype(str), "objetivos_fito")
    u = pd.read_excel(x, "UNIDADES")
    u.columns = ["cod", "unidad", "como_se_dice"]
    reemplazar_tabla(con, u, "unidades")
    return (f"Catálogo cargado: {len(act)} actividades, {len(largo)} cruces actividad×área, "
            f"{len(o)} objetivos fitosanitarios.")


# ----------------------------------------------------------------------
def cargar_finca(secretos, cod_finca, archivo):
    cod_finca = cod_finca.upper()
    if cod_finca not in secretos.get("fincas", {}):
        raise ValueError(f"La finca {cod_finca} no tiene su base en los Secrets (sección [fincas.{cod_finca}]).")
    x = pd.ExcelFile(archivo)
    con = conectar_desde_secretos(secretos, "fincas", cod_finca)
    crear_tablas(con, TABLAS_FINCA)

    # Datos de la finca
    f = pd.read_excel(x, "FINCA").iloc[0]
    nombre = texto(f["FINCA"]) or cod_finca
    datos = pd.DataFrame([{"cod_finca": cod_finca, "nombre": nombre, "propietario": texto(f["PROPIETARIO"]),
                           "municipio": texto(f["MUNICIPIO"]),
                           "area_ha": pd.to_numeric(f["ÁREA TOTAL (ha)"], errors="coerce")}])
    reemplazar_tabla(con, datos, "finca")

    # Perfil (cultivos y preguntas Sí/No)
    pf = pd.read_excel(x, "PERFIL")
    perfil = pd.DataFrame({"cod": pf["COD"], "tipo": pf["TIPO"],
                           "respuesta": pf["RESPUESTA (Sí/No)"].fillna("No").map(texto)})
    reemplazar_tabla(con, perfil, "perfil")
    perfil_si = set(perfil.loc[perfil["respuesta"].str.upper().isin(["SÍ", "SI"]), "cod"])

    # Actividades que usa la finca: se CALCULAN aquí (no dependemos de las fórmulas del Excel)
    cat = leer_sql(conectar_desde_secretos(secretos, "catalogo"), "SELECT cod, cultivos, requiere FROM actividades")
    if cat.empty:
        raise ValueError("El catálogo está vacío: primero carga el Catálogo Maestro.")
    af = pd.read_excel(x, "ACTIVIDADES_FINCA")[["COD", "AJUSTE (Sí/No)", "NOTA"]]
    af.columns = ["cod", "ajuste", "nota"]
    af["cod"] = af["cod"].astype(int)
    cat = cat.merge(af, on="cod", how="left")
    cat["sugerido"] = [actividad_sugerida(c, r, perfil_si) for c, r in zip(cat["cultivos"], cat["requiere"])]
    cat["ajuste"] = cat["ajuste"].map(texto)
    cat["usar"] = [aj if aj in ("Sí", "No") else sug for aj, sug in zip(cat["ajuste"], cat["sugerido"])]
    reemplazar_tabla(con, cat[["cod", "usar", "ajuste", "nota"]].fillna(""), "actividades_finca")

    # Ubicaciones
    ub = pd.read_excel(x, "UBICACIONES")
    ub = ub[ub["UBICACIÓN"].notna() & (ub["UBICACIÓN"].astype(str).str.strip() != "")]
    ubic = pd.DataFrame({
        "ubicacion": ub["UBICACIÓN"].map(texto).str.upper(),
        "area": ub["ÁREA"].map(texto).str.upper(),
        "cultivo": ub["CULTIVO"].map(texto),
        "cultivo_cod": ub["CULTIVO"].map(cultivo_a_codigos),
        "alias": ub["ALIAS (cómo le dicen)"].map(texto),
        "area_ha": pd.to_numeric(ub["ÁREA (ha)"], errors="coerce"),
        "n_plantas": pd.to_numeric(ub["N° PLANTAS"], errors="coerce"),
        "activa": ub["ACTIVA"].map(texto).replace("", "Sí"),
    })
    malas = sorted(set(ubic["area"]) - set(AREAS_MATRIZ))
    if malas:
        raise ValueError(f"Estas áreas no existen en el catálogo: {malas}. Usa: {AREAS_MATRIZ}")
    reemplazar_tabla(con, ubic, "ubicaciones")

    # Registrar la finca en la base de control
    ctl = conectar_desde_secretos(secretos, "control")
    crear_tablas(ctl, TABLAS_CONTROL)
    ejecutar(ctl, "INSERT OR REPLACE INTO fincas (cod_finca, nombre, propietario, municipio, area_ha, activa) "
                  "VALUES (?,?,?,?,?,1)",
             (cod_finca, nombre, datos["propietario"][0], datos["municipio"][0],
              None if pd.isna(datos["area_ha"][0]) else float(datos["area_ha"][0])))
    return (f"Finca {cod_finca} – {nombre}: {int((cat['usar'] == 'Sí').sum())} actividades activas, "
            f"{len(ubic)} ubicaciones.")


# ----------------------------------------------------------------------
def guardar_usuario(secretos, usuario, nombre, rol, fincas, clave):
    """Crea o actualiza un usuario. La clave nunca se guarda: solo su huella."""
    rol = rol.upper()
    if rol not in ("ADMIN", "ASESOR", "SUPERVISOR", "DUENO"):
        raise ValueError("Rol no válido. Usa ADMIN, ASESOR, SUPERVISOR o DUENO.")
    if len(clave) < 6:
        raise ValueError("La clave debe tener al menos 6 caracteres.")
    usuario = usuario.strip().lower()
    if not usuario:
        raise ValueError("Falta el usuario.")
    sal, huella = huella_clave(clave)
    ctl = conectar_desde_secretos(secretos, "control")
    crear_tablas(ctl, TABLAS_CONTROL)
    ejecutar(ctl, "INSERT OR REPLACE INTO usuarios (usuario, nombre, rol, sal, clave_hash, activo, clave_movil) "
                  "VALUES (?,?,?,?,?,1,?)", (usuario, nombre.upper(), rol, sal, huella, huella_movil(clave)))
    ejecutar(ctl, "DELETE FROM usuario_finca WHERE usuario = ?", (usuario,))
    for f in fincas:
        ejecutar(ctl, "INSERT OR IGNORE INTO usuario_finca (usuario, cod_finca) VALUES (?,?)", (usuario, f.upper()))
    return f"Usuario {usuario} ({rol}) listo. Fincas: {', '.join(fincas) or 'todas (ADMIN)'}"


def crear_usuario(secretos, usuario, nombre, rol, fincas):
    """Versión para cmd: pide la clave sin mostrarla."""
    clave = getpass.getpass(f"Clave para {usuario}: ")
    if clave != getpass.getpass("Repite la clave: "):
        sys.exit("Las claves no coinciden.")
    return guardar_usuario(secretos, usuario, nombre, rol, fincas, clave)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    s = leer_secretos()
    orden = sys.argv[1].lower()
    try:
        if orden == "catalogo" and len(sys.argv) == 3:
            print(cargar_catalogo(s, sys.argv[2]))
        elif orden == "finca" and len(sys.argv) == 4:
            print(cargar_finca(s, sys.argv[2], sys.argv[3]))
        elif orden == "usuario" and len(sys.argv) >= 5:
            print(crear_usuario(s, sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[5:]))
        else:
            sys.exit(__doc__)
    except ValueError as e:
        sys.exit(str(e))

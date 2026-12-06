# -*- coding: utf-8 -*-
"""
costos.py  —  Motor de costos de AGRAMORI (por finca y por mes).

Mismas reglas validadas en AGROKAHAI:
  * MANO DE OBRA: % de horas del mes de cada persona en cada labor × su nómina del mes.
    VIAJE (146) y COMPENSATORIO/DESCANSO (145) quedan SIN horas ni nómina: su parte
    se reparte entre las demás labores de esa persona en el mes (así cuadra con la nómina).
  * ALIMENTACIÓN (igual que AGROKAHAI): valor por comida = mercado del mes ÷ comidas del mes
    (o el valor que se escriba a mano). Cada persona carga sus comidas del mes × valor por comida,
    repartido entre sus labores según sus horas (aquí SÍ cuentan Viaje y Compensatorio, porque
    la gente come en la finca). Si en el mes no se registraron comidas, el mercado se reparte por horas.
    La mano de obra de cocina ya entra sola, como labor 8-COCINA en el CASINO.
  * INSUMOS: cantidad consumida × precio promedio de las compras de ese producto
    hasta la fecha del consumo (versión 1; el PEPS completo llega con Inventario).
"""
import pandas as pd

from db import leer_sql

SIN_NOMINA = {145, 146}  # Compensatorio/Descanso y Viaje


def rango_mes(anio, mes):
    ini = f"{anio}-{mes:02d}-01"
    fin = f"{anio + 1}-01-01" if mes == 12 else f"{anio}-{mes + 1:02d}-01"
    return ini, fin


def calcular_costos_mes(con, anio, mes):
    """Devuelve una fila por (CECO, Rubro, Ubicación, Actividad) con horas y costos del mes."""
    anio, mes = int(anio), int(mes)
    ini, fin = rango_mes(anio, mes)
    reg = leer_sql(con, """SELECT registro_id, fecha, persona_id, cod, actividad, ubicacion, ceco, rubro,
                                  horas, producto, cant_producto, producto_2, cant_producto_2
                           FROM registros WHERE fecha >= ? AND fecha < ?""", (ini, fin))
    columnas = ["ceco", "rubro", "ubicacion", "cod", "actividad", "horas",
                "mano_obra", "alimentacion", "insumos", "total"]
    if reg.empty:
        return pd.DataFrame(columns=columnas)
    reg["horas"] = pd.to_numeric(reg["horas"], errors="coerce").fillna(0.0)
    reg["cod"] = reg["cod"].astype(int)

    # --- Mano de obra
    nom = leer_sql(con, "SELECT persona_id, valor_nomina FROM nomina_mes WHERE anio = ? AND mes = ?", (anio, mes))
    reg["horas_costeo"] = reg["horas"].where(~reg["cod"].isin(SIN_NOMINA), 0.0)
    total_persona = reg.groupby("persona_id")["horas_costeo"].transform("sum")
    reg = reg.merge(nom, on="persona_id", how="left")
    reg["valor_nomina"] = pd.to_numeric(reg["valor_nomina"], errors="coerce").fillna(0.0)
    reg["mano_obra"] = (reg["horas_costeo"] / total_persona.where(total_persona > 0)).fillna(0.0) * reg["valor_nomina"]

    # --- Alimentación
    ali = leer_sql(con, "SELECT valor_mercado, valor_por_comida FROM alimentacion_mes WHERE anio = ? AND mes = ?", (anio, mes))
    mercado = float(pd.to_numeric(ali["valor_mercado"], errors="coerce").fillna(0).sum()) if not ali.empty else 0.0
    manual = float(pd.to_numeric(ali["valor_por_comida"], errors="coerce").fillna(0).sum()) if not ali.empty else 0.0
    com = leer_sql(con, "SELECT persona_id, SUM(comidas) AS comidas FROM alimentacion_dia WHERE fecha >= ? AND fecha < ? "
                        "GROUP BY persona_id", (ini, fin))
    total_comidas = float(pd.to_numeric(com["comidas"], errors="coerce").fillna(0).sum()) if not com.empty else 0.0
    if total_comidas > 0:
        valor_comida = manual if manual > 0 else (mercado / total_comidas)
        reg = reg.merge(com, on="persona_id", how="left")
        reg["comidas"] = pd.to_numeric(reg["comidas"], errors="coerce").fillna(0.0)
        horas_persona = reg.groupby("persona_id")["horas"].transform("sum")
        reg["alimentacion"] = (reg["horas"] / horas_persona.where(horas_persona > 0)).fillna(0.0) * reg["comidas"] * valor_comida
    else:
        horas_mes = reg["horas"].sum()
        reg["alimentacion"] = reg["horas"] / horas_mes * mercado if horas_mes > 0 else 0.0

    # --- Insumos (precio promedio de compras hasta la fecha del consumo)
    reg["insumos"] = 0.0
    compras = None
    for col_p, col_c in (("producto", "cant_producto"), ("producto_2", "cant_producto_2")):  # equipo 1 y equipo 2
        con_producto = reg[col_p].notna() & (reg[col_p].astype(str).str.strip() != "")
        if not con_producto.any():
            continue
        if compras is None:
            compras = leer_sql(con, "SELECT fecha, producto, cantidad, valor_total FROM compras WHERE fecha < ?", (fin,))
        for i, r in reg[con_producto].iterrows():
            c = compras[(compras["producto"] == r[col_p]) & (compras["fecha"] <= r["fecha"])]
            cant = pd.to_numeric(c["cantidad"], errors="coerce").sum()
            if cant > 0:
                precio = pd.to_numeric(c["valor_total"], errors="coerce").sum() / cant
                reg.at[i, "insumos"] += precio * float(r[col_c] or 0)

    reg["total"] = reg["mano_obra"] + reg["alimentacion"] + reg["insumos"]
    out = (reg.groupby(["ceco", "rubro", "ubicacion", "cod", "actividad"], as_index=False)
              [["horas", "mano_obra", "alimentacion", "insumos", "total"]].sum())
    return out.sort_values(["ceco", "rubro", "ubicacion", "cod"])[columnas]


def personas_sin_nomina(con, anio, mes):
    """Personas con horas en el mes pero sin nómina cargada (su mano de obra queda en 0)."""
    ini, fin = rango_mes(int(anio), int(mes))
    return leer_sql(con, """SELECT DISTINCT p.nombre FROM registros r JOIN personal p ON p.persona_id = r.persona_id
                            WHERE r.fecha >= ? AND r.fecha < ?
                              AND r.persona_id NOT IN (SELECT persona_id FROM nomina_mes WHERE anio = ? AND mes = ?)
                            ORDER BY p.nombre""", (ini, fin, int(anio), int(mes)))["nombre"].tolist()


def resumen_alimentacion(con, anio, mes):
    """Comidas del mes (desde la captura) y valor por comida."""
    ini, fin = rango_mes(int(anio), int(mes))
    com = leer_sql(con, "SELECT COALESCE(SUM(comidas),0) AS n FROM alimentacion_dia WHERE fecha >= ? AND fecha < ?", (ini, fin))
    return int(com["n"][0] or 0)


def comidas_sin_labores(con, anio, mes):
    """Personas que comieron en el mes pero no tienen labores registradas: su alimentación no se puede repartir."""
    ini, fin = rango_mes(int(anio), int(mes))
    return leer_sql(con, """SELECT p.nombre, SUM(a.comidas) AS comidas FROM alimentacion_dia a
                            JOIN personal p ON p.persona_id = a.persona_id
                            WHERE a.fecha >= ? AND a.fecha < ? AND a.comidas > 0
                              AND a.persona_id NOT IN (SELECT persona_id FROM registros WHERE fecha >= ? AND fecha < ?)
                            GROUP BY p.nombre ORDER BY p.nombre""", (ini, fin, ini, fin))

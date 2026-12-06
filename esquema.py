# -*- coding: utf-8 -*-
"""
esquema.py  —  Tablas de las tres bases de AGRAMORI.

Regla de oro: TODAS las bases de finca tienen exactamente las mismas tablas.
Así un arreglo en el código sirve para las 10 fincas a la vez.
"CREATE TABLE IF NOT EXISTS" nunca borra nada: se puede correr las veces que sea.
"""

# ----------------------------------------------------------------------
# 1. CONTROL  (usuarios, roles, fincas)
# ----------------------------------------------------------------------
TABLAS_CONTROL = [
    """CREATE TABLE IF NOT EXISTS fincas (
        cod_finca   TEXT PRIMARY KEY,      -- F01, F02...
        nombre      TEXT NOT NULL,
        propietario TEXT,
        municipio   TEXT,
        area_ha     REAL,
        activa      INTEGER DEFAULT 1
    )""",
    """CREATE TABLE IF NOT EXISTS usuarios (
        usuario     TEXT PRIMARY KEY,      -- con lo que inicia sesión (minúsculas)
        nombre      TEXT NOT NULL,
        rol         TEXT NOT NULL,         -- ADMIN, ASESOR, SUPERVISOR, DUENO
        sal         TEXT NOT NULL,         -- la clave NUNCA se guarda: solo su huella
        clave_hash  TEXT NOT NULL,
        activo      INTEGER DEFAULT 1
    )""",
    """CREATE TABLE IF NOT EXISTS usuario_finca (
        usuario     TEXT NOT NULL,
        cod_finca   TEXT NOT NULL,
        PRIMARY KEY (usuario, cod_finca)
    )""",
]

# ----------------------------------------------------------------------
# 2. CATÁLOGO MAESTRO  (común a todas las fincas; solo lo edita el administrador)
# ----------------------------------------------------------------------
TABLAS_CATALOGO = [
    """CREATE TABLE IF NOT EXISTS actividades (
        cod INTEGER PRIMARY KEY, actividad TEXT, grupo TEXT, tipo_registro TEXT,
        cultivos TEXT, requiere TEXT, unidad TEXT, dato_extra TEXT,
        frecuencia TEXT, fuente TEXT, sinonimos TEXT
    )""",
    # La MATRIZ guardada "a lo largo": una fila por cada (actividad, área) permitida
    """CREATE TABLE IF NOT EXISTS matriz (
        cod INTEGER, area TEXT, rubro TEXT, PRIMARY KEY (cod, area)
    )""",
    """CREATE TABLE IF NOT EXISTS areas (
        area TEXT PRIMARY KEY, ceco TEXT, rubro_defecto TEXT, descripcion TEXT, ejemplos TEXT
    )""",
    """CREATE TABLE IF NOT EXISTS rubros (rubro TEXT PRIMARY KEY, regla_divisor TEXT)""",
    """CREATE TABLE IF NOT EXISTS cultivos (cod TEXT PRIMARY KEY, cultivo TEXT)""",
    """CREATE TABLE IF NOT EXISTS perfil_preguntas (cod TEXT PRIMARY KEY, pregunta TEXT)""",
    """CREATE TABLE IF NOT EXISTS objetivos_fito (
        cod TEXT PRIMARY KEY, nombre_comun TEXT, nombre_cientifico TEXT, tipo TEXT,
        cultivos TEXT, estatus TEXT, actividades TEXT, metodo TEXT, umbral TEXT, fuente TEXT
    )""",
    """CREATE TABLE IF NOT EXISTS unidades (cod TEXT PRIMARY KEY, unidad TEXT, como_se_dice TEXT)""",
]

# ----------------------------------------------------------------------
# 3. FINCA  (una base por finca; misma estructura en todas)
# ----------------------------------------------------------------------
TABLAS_FINCA = [
    """CREATE TABLE IF NOT EXISTS finca (
        cod_finca TEXT PRIMARY KEY, nombre TEXT, propietario TEXT, municipio TEXT, area_ha REAL
    )""",
    """CREATE TABLE IF NOT EXISTS perfil (cod TEXT PRIMARY KEY, tipo TEXT, respuesta TEXT)""",
    # Qué actividades usa ESTA finca (sugeridas por el perfil + ajustes manuales)
    """CREATE TABLE IF NOT EXISTS actividades_finca (
        cod INTEGER PRIMARY KEY, usar TEXT, ajuste TEXT, nota TEXT
    )""",
    """CREATE TABLE IF NOT EXISTS ubicaciones (
        ubicacion TEXT PRIMARY KEY,   -- PLÁTANO, NARANJA, VIVERO, CASINO...
        area TEXT NOT NULL,           -- LOTE, VIVERO, ACOPIO, TALLER... (define CECO y rubro)
        cultivo TEXT,                 -- como lo escribió la finca (ej. CACAO+PLÁTANO)
        cultivo_cod TEXT,             -- códigos del catálogo (ej. CAO,PLA) para filtrar labores
        alias TEXT, area_ha REAL, n_plantas INTEGER, activa TEXT DEFAULT 'Sí'
    )""",
    """CREATE TABLE IF NOT EXISTS personal (
        persona_id INTEGER PRIMARY KEY AUTOINCREMENT,
        nombre TEXT NOT NULL,         -- siempre en MAYÚSCULAS
        cedula TEXT, cargo TEXT, fecha_ingreso TEXT, activo INTEGER DEFAULT 1
    )""",
    """CREATE TABLE IF NOT EXISTS equipos (
        equipo TEXT PRIMARY KEY, tipo TEXT, combustible TEXT, activo INTEGER DEFAULT 1
    )""",
    # Registro de campo. CECO, rubro y descripción se GUARDAN al capturar:
    # si mañana cambia la matriz, los meses ya cerrados no se mueven.
    """CREATE TABLE IF NOT EXISTS registros (
        registro_id  INTEGER PRIMARY KEY AUTOINCREMENT,
        fecha        TEXT NOT NULL,
        persona_id   INTEGER NOT NULL,
        cod          INTEGER NOT NULL,
        actividad    TEXT,
        ubicacion    TEXT NOT NULL,
        area         TEXT,
        ceco         TEXT,
        rubro        TEXT,
        descripcion  TEXT,
        hora_entrada TEXT,
        hora_salida  TEXT,
        horas        REAL,
        equipo_1     TEXT,
        equipo_2     TEXT,
        cantidad     REAL,            -- lo que rindió la labor (plantas, kg, bolsas...)
        unidad       TEXT,
        producto     TEXT,            -- insumo consumido (si aplica)
        cant_producto REAL,
        unidad_producto TEXT,
        producto_2   TEXT,            -- insumo que gastó el equipo 2 (ej. gasolina de la estacionaria)
        cant_producto_2 REAL,
        unidad_producto_2 TEXT,
        objetivo     TEXT,            -- plaga/enfermedad (aplicaciones y monitoreos)
        observacion  TEXT,
        origen       TEXT DEFAULT 'PC',   -- PC o CELULAR
        usuario      TEXT,
        creado_en    TEXT
    )""",
    "CREATE INDEX IF NOT EXISTS idx_reg_fecha ON registros(fecha)",
    "CREATE INDEX IF NOT EXISTS idx_reg_persona ON registros(persona_id, fecha)",
    # Inventario (fase 1): compras y bodegas. Los consumos salen de 'registros'.
    """CREATE TABLE IF NOT EXISTS bodegas (bodega TEXT PRIMARY KEY, ubicacion TEXT)""",
    """CREATE TABLE IF NOT EXISTS productos (
        producto TEXT PRIMARY KEY, unidad TEXT, tipo TEXT, stock_minimo REAL
    )""",
    """CREATE TABLE IF NOT EXISTS compras (
        compra_id INTEGER PRIMARY KEY AUTOINCREMENT, fecha TEXT, producto TEXT, cantidad REAL,
        unidad TEXT, valor_total REAL, precio_unitario REAL, proveedor TEXT, factura TEXT, bodega TEXT
    )""",
    # Nómina y alimentación del mes (igual que AGROKAHAI)
    """CREATE TABLE IF NOT EXISTS nomina_mes (
        persona_id INTEGER, anio INTEGER, mes INTEGER, valor_nomina REAL,
        PRIMARY KEY (persona_id, anio, mes)
    )""",
    """CREATE TABLE IF NOT EXISTS alimentacion_mes (
        anio INTEGER, mes INTEGER, valor_mercado REAL, n_comidas INTEGER, valor_por_comida REAL,
        PRIMARY KEY (anio, mes)
    )""",
    # Imágenes de la finca (foto del cabezote), guardadas como texto base64
    """CREATE TABLE IF NOT EXISTS imagenes (clave TEXT PRIMARY KEY, b64 TEXT)""",
    # Comidas que recibió cada persona cada día (se registra en Captura de Campo)
    """CREATE TABLE IF NOT EXISTS alimentacion_dia (
        fecha TEXT, persona_id INTEGER, comidas INTEGER, PRIMARY KEY (fecha, persona_id)
    )""",
    # Producción y censo (divisores del costo unitario)
    """CREATE TABLE IF NOT EXISTS produccion (
        prod_id INTEGER PRIMARY KEY AUTOINCREMENT, fecha TEXT, ubicacion TEXT,
        cantidad REAL, unidad TEXT, calidad TEXT
    )""",
    """CREATE TABLE IF NOT EXISTS censo (
        ubicacion TEXT, anio INTEGER, plantas_vivas INTEGER, PRIMARY KEY (ubicacion, anio)
    )""",
]


# Columnas que se agregaron después de crear las primeras bases (tabla, columna, tipo).
COLUMNAS_NUEVAS = [
    ("registros", "producto_2", "TEXT"),
    ("registros", "cant_producto_2", "REAL"),
    ("registros", "unidad_producto_2", "TEXT"),
    # App de campo (celular)
    ("registros", "id_movil", "TEXT"),          # código único que pone el celular: reenviar no duplica
    ("usuarios", "clave_movil", "TEXT"),        # huella de la clave que puede verificar el servidor del celular
    ("cit_visitas", "hora_inicio", "TEXT"),
    ("cit_visitas", "hora_fin", "TEXT"),
    ("cit_visitas", "recorrido_id", "TEXT"),
    ("cit_arboles", "lat", "REAL"),
    ("cit_arboles", "lon", "REAL"),
    ("cit_arboles", "precision_m", "REAL"),
    ("cit_arboles", "capturado_en", "TEXT"),
    ("cit_arboles", "punto_plan", "INTEGER"),
    ("cit_arboles", "dist_plan_m", "REAL"),
]
# Índices que dependen de columnas nuevas (se crean después de agregarlas)
INDICES_NUEVOS = [
    ("registros", "CREATE UNIQUE INDEX IF NOT EXISTS idx_reg_movil ON registros(id_movil)"),
]


def crear_tablas(con, tablas):
    """Crea las tablas que falten y agrega las columnas nuevas. Nunca borra datos."""
    for ddl in tablas:
        con.execute(ddl)
    con.commit()
    texto = " ".join(tablas)
    for tabla, columna, tipo in COLUMNAS_NUEVAS:
        if f"EXISTS {tabla} (" not in texto:
            continue
        try:
            con.execute(f"ALTER TABLE {tabla} ADD COLUMN {columna} {tipo}")
            con.commit()
        except Exception:
            pass  # ya existía
    for tabla, ddl in INDICES_NUEVOS:
        if f"EXISTS {tabla} (" in texto:
            try:
                con.execute(ddl)
                con.commit()
            except Exception:
                pass

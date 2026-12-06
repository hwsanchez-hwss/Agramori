# -*- coding: utf-8 -*-
"""
reglas.py  —  Las reglas del negocio, en un solo lugar.

Aquí vive la "columna vertebral":
  * Qué actividades usa una finca (según su perfil).
  * Qué actividades se pueden capturar en una ubicación.
  * Cómo se deduce CECO + rubro + descripción del cruce actividad × área.
  * Cómo se guardan las claves de los usuarios (sin guardar la clave).
"""
import hashlib
import secrets
import unicodedata

# ----------------------------------------------------------------------
# Cultivos: lo que escribe la finca -> código del catálogo
# ----------------------------------------------------------------------
PALABRAS_CULTIVO = {
    "CACAY": "CCY", "CACAO": "CAO", "CAFE": "CAF", "AGUACATE": "AGU",
    "CITRICO": "CIT", "NARANJA": "CIT", "LIMON": "CIT", "MANDARINA": "CIT", "LIMA": "CIT", "TANGELO": "CIT",
    "PLATANO": "PLA", "BANANO": "PLA", "COCO": "COC",
}


def sin_tildes(texto):
    texto = unicodedata.normalize("NFKD", str(texto or ""))
    return "".join(c for c in texto if not unicodedata.combining(c)).upper()


def cultivo_a_codigos(texto):
    """'CACAO+PLÁTANO' -> 'CAO,PLA'.  'CÍTRICOS' -> 'CIT'.  '' -> ''."""
    limpio = sin_tildes(texto)
    codigos = []
    for palabra, cod in PALABRAS_CULTIVO.items():
        if palabra in limpio and cod not in codigos:
            codigos.append(cod)
    return ",".join(codigos)


# ----------------------------------------------------------------------
# Qué actividades usa la finca
# ----------------------------------------------------------------------
def actividad_sugerida(cultivos_act, requiere, perfil_si):
    """
    cultivos_act : 'TODOS' o 'AGU,CIT,...' (columna CULTIVOS del catálogo)
    requiere     : '' o un código de pregunta del perfil ('VIV', 'TRA', 'CAS'...)
    perfil_si    : conjunto de códigos del perfil marcados 'Sí' (cultivos y preguntas)
    """
    cultivos_act = (cultivos_act or "TODOS").upper()
    ok_cultivo = cultivos_act == "TODOS" or any(c.strip() in perfil_si for c in cultivos_act.split(","))
    ok_requiere = (not requiere) or (requiere in perfil_si)
    return "Sí" if (ok_cultivo and ok_requiere) else "No"


# ----------------------------------------------------------------------
# Qué se puede capturar en una ubicación
# ----------------------------------------------------------------------
def actividades_permitidas(actividades, matriz, activas_finca, ubicacion):
    """
    actividades   : DataFrame del catálogo (cod, actividad, cultivos, ...)
    matriz        : DataFrame (cod, area, rubro)
    activas_finca : conjunto de códigos que la finca usa
    ubicacion     : dict/Serie con 'area' y 'cultivo_cod'
    Devuelve el DataFrame de actividades que se pueden registrar ahí, con su rubro.
    """
    area = ubicacion["area"]
    cult_ubic = set(c for c in str(ubicacion.get("cultivo_cod") or "").split(",") if c)
    m = matriz[matriz["area"] == area][["cod", "rubro"]]
    df = actividades.merge(m, on="cod", how="inner")
    df = df[df["cod"].isin(activas_finca)]

    def cultivo_ok(cultivos_act):
        cultivos_act = (cultivos_act or "TODOS").upper()
        if cultivos_act == "TODOS" or not cult_ubic:
            return True
        return bool(cult_ubic & set(c.strip() for c in cultivos_act.split(",")))

    return df[df["cultivos"].apply(cultivo_ok)].sort_values("cod")


def resolver_costeo(rubro_matriz, area_fila):
    """
    rubro_matriz : lo que dice la matriz para (actividad, área). '*' = rubro por defecto del área.
    area_fila    : fila del catálogo 'areas' (ceco, rubro_defecto, descripcion)
    Devuelve (ceco, rubro, descripcion).
    """
    rubro = area_fila["rubro_defecto"] if rubro_matriz in ("*", "", None) else rubro_matriz
    return area_fila["ceco"], rubro, area_fila["descripcion"]


# ----------------------------------------------------------------------
# Claves de usuario: se guarda una "huella" (PBKDF2), nunca la clave
# ----------------------------------------------------------------------
def huella_clave(clave, sal=None):
    sal = sal or secrets.token_hex(16)
    h = hashlib.pbkdf2_hmac("sha256", clave.encode("utf-8"), bytes.fromhex(sal), 200_000).hex()
    return sal, h


def clave_correcta(clave, sal, huella):
    return secrets.compare_digest(huella_clave(clave, sal)[1], huella)


# ----------------------------------------------------------------------
# Huella para la app del celular (servidor Cloudflare: máximo 100.000 vueltas)
# Formato: pbkdf2_sha256$<vueltas>$<sal base64>$<hash base64>
# ----------------------------------------------------------------------
def huella_movil(clave, vueltas=100_000):
    import base64
    sal = secrets.token_bytes(16)
    h = hashlib.pbkdf2_hmac("sha256", clave.encode("utf-8"), sal, vueltas)
    return f"pbkdf2_sha256${vueltas}${base64.b64encode(sal).decode()}${base64.b64encode(h).decode()}"

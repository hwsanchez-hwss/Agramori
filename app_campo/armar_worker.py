# -*- coding: utf-8 -*-
"""
Arma worker.js: un solo archivo con el servidor y la app del celular adentro,
listo para pegar en Cloudflare (Workers → agramori-campo → Editar código).

Uso:  python armar_worker.py
"""
import base64
import json
from datetime import datetime
from pathlib import Path

AQUI = Path(__file__).parent
TIPOS = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
         ".webmanifest": "application/manifest+json", ".png": "image/png", ".jpg": "image/jpeg", ".svg": "image/svg+xml"}

version = datetime.now().strftime("%Y.%m.%d-%H%M")
assets = {}
for f in sorted((AQUI / "publico").iterdir()):
    tipo = TIPOS.get(f.suffix)
    if not tipo:
        continue
    if f.suffix in (".png", ".jpg"):
        assets["/" + f.name] = {"tipo": tipo, "b64": base64.b64encode(f.read_bytes()).decode()}
    else:
        assets["/" + f.name] = {"tipo": tipo, "texto": f.read_text(encoding="utf-8").replace("__VERSION__", version)}

servidor = (AQUI / "servidor.js").read_text(encoding="utf-8").replace("__VERSION__", version)
cabeza, _, resto = servidor.partition('const VERSION_APP')
salida = cabeza + "const ASSETS = " + json.dumps(assets, ensure_ascii=False) + ";\n\nconst VERSION_APP" + resto
(AQUI / "worker.js").write_text(salida, encoding="utf-8")
print(f"worker.js listo — versión {version}, {len(salida) // 1024} KB")

# AGRAMORI Campo — app del celular

App que se instala desde el navegador del celular y funciona **sin señal**:

- **Jornales:** día, trabajador, comidas y varias actividades (con 2 equipos y sus insumos).
- **Monitoreo de cítricos:** plan del día (árboles a muestrear por lote), ruta en W dentro del lote,
  guía al siguiente árbol, captura con GPS por árbol, recorrido y resumen con semáforos.

Todo se guarda primero en el celular y se envía solo cuando hay señal. En AGRAMORI (PC) aparece en
Captura de Campo, Monitoreo Cítricos y **Mapa → Monitoreo en campo**.

## Publicarla en Netlify (recomendado: se actualiza sola con cada cambio en GitHub)

1. Entra a **app.netlify.com → Add new site → Import an existing project → GitHub** y escoge el
   repositorio **Agramori** (si no aparece, dale *Configure the Netlify app on GitHub* y autoriza Agramori).
2. En la configuración de la publicación escribe solo esto:
   - **Base directory:** `app_campo`
   - Lo demás (Build command, Publish directory, Functions) lo toma solo de `app_campo/netlify.toml`.
3. **Site configuration → Environment variables → Add a variable** (una por una). Los valores son los
   mismos de los Secrets de AGRAMORI en Streamlit (`[control]`, `[catalogo]`, `[fincas.F01]`):

   | Variable | Valor |
   |---|---|
   | `CONTROL_URL` | url de `[control]` |
   | `CONTROL_TOKEN` | token de `[control]` (marca *Contains secret values*) |
   | `CATALOGO_URL` | url de `[catalogo]` |
   | `CATALOGO_TOKEN` | token de `[catalogo]` (secreto) |
   | `FINCA_F01_URL` | url de `[fincas.F01]` |
   | `FINCA_F01_TOKEN` | token de `[fincas.F01]` (secreto) |
   | `SESSION_SECRET` | una frase larga inventada (secreto) |

   Cada finca nueva: agrega `FINCA_F02_URL` y `FINCA_F02_TOKEN`, y así.
4. **Deploys → Trigger deploy → Deploy site** (las variables solo se leen al publicar).
5. Ponle nombre: **Site configuration → Change site name** → `agramori-campo`.
6. Abre `https://agramori-campo.netlify.app/api/estado`: debe decir `"listo": true`.

Cada vez que se sube un cambio a GitHub, Netlify publica la versión nueva solo.

## Archivos

| Archivo | Para qué |
|---|---|
| `servidor.js` | Código del servidor (ingreso, listas, recibir datos). |
| `publico/` | La app del celular (index.html, sw.js, manifiesto, íconos, logo). |
| `netlify.toml`, `construir.mjs`, `netlify/functions/api.mjs` | Publicación en Netlify. |
| `worker.js`, `armar_worker.py` | Alternativa: publicación en Cloudflare (un solo archivo para pegar). |

## Alternativa: Cloudflare

1. **dash.cloudflare.com → Workers & Pages → Create Worker** `agramori-campo` → **Deploy**.
2. **Edit code** → pega `worker.js` → **Deploy**.
3. **Settings → Variables and Secrets:** las mismas variables de la tabla de arriba.
4. Abre `https://agramori-campo.<tu-cuenta>.workers.dev/api/estado`.

## Usuarios

Son los mismos de AGRAMORI (roles ADMIN, ASESOR y SUPERVISOR). Cada usuario debe **entrar una vez
a AGRAMORI en el PC** después de esta actualización: ahí se guarda la huella de la clave que entiende
el servidor del celular. Los usuarios nuevos o con clave cambiada ya quedan listos.

## Actualizar la app

- **Netlify:** basta subir los cambios a GitHub; se publica solo.
- **Cloudflare:** corre `python armar_worker.py` y vuelve a pegar `worker.js`.

Los celulares toman la versión nueva la próxima vez que abren la app con señal.

_Publicada en Netlify: https://agramori-campo.netlify.app_

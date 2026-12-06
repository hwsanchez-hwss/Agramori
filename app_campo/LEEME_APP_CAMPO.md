# AGRAMORI Campo — app del celular

App que se instala desde el navegador del celular y funciona **sin señal**:

- **Jornales:** día, trabajador, comidas y varias actividades (con 2 equipos y sus insumos).
- **Monitoreo de cítricos:** plan del día (árboles a muestrear por lote), ruta en W dentro del lote,
  guía al siguiente árbol, captura con GPS por árbol, recorrido y resumen con semáforos.

Todo se guarda primero en el celular y se envía solo cuando hay señal. En AGRAMORI (PC) aparece en
Captura de Campo, Monitoreo Cítricos y **Mapa → Monitoreo en campo**.

## Archivos

| Archivo | Para qué |
|---|---|
| `worker.js` | **El que se pega en Cloudflare.** Trae adentro el servidor y la app. |
| `servidor.js` | Código del servidor (ingreso, listas, recibir datos). |
| `publico/` | La app del celular (index.html, sw.js, manifiesto, íconos). |
| `armar_worker.py` | Vuelve a armar `worker.js` después de cambiar `servidor.js` o `publico/`. |

## Publicarla en Cloudflare (una sola vez)

1. Entra a **dash.cloudflare.com → Workers & Pages → Create → Create Worker**.
   Nombre: `agramori-campo` → **Deploy**.
2. **Edit code** → borra todo → pega el contenido de `worker.js` → **Deploy**.
3. **Settings → Variables and Secrets → Add**. Copia los valores de los Secrets de AGRAMORI en Streamlit
   (`[control]`, `[catalogo]`, `[fincas.F01]`). Las URL como *Text*; los tokens y la frase como *Secret*:

   | Variable | Valor |
   |---|---|
   | `CONTROL_URL` | url de `[control]` |
   | `CONTROL_TOKEN` | token de `[control]` (Secret) |
   | `CATALOGO_URL` | url de `[catalogo]` |
   | `CATALOGO_TOKEN` | token de `[catalogo]` (Secret) |
   | `FINCA_F01_URL` | url de `[fincas.F01]` |
   | `FINCA_F01_TOKEN` | token de `[fincas.F01]` (Secret) |
   | `SESSION_SECRET` | una frase larga inventada (Secret) |

   Cada finca nueva: agrega `FINCA_F02_URL` y `FINCA_F02_TOKEN`, y así.
4. Abre `https://agramori-campo.<tu-cuenta>.workers.dev/api/estado`: debe decir `"listo": true`.

## Usuarios

Son los mismos de AGRAMORI (roles ADMIN, ASESOR y SUPERVISOR). Cada usuario debe **entrar una vez
a AGRAMORI en el PC** después de esta actualización: ahí se guarda la huella de la clave que entiende
el servidor del celular. Los usuarios nuevos o con clave cambiada ya quedan listos.

## Actualizar la app

Cambia `servidor.js` o `publico/`, corre `python armar_worker.py` y vuelve a pegar `worker.js` en
Cloudflare. Los celulares toman la versión nueva la próxima vez que abren la app con señal.

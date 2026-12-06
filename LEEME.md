# AGRAMORI — versión 0.4

App multifinca: una sola app, una base de datos por finca, el mismo catálogo de actividades para todas.

## Qué trae
| Pestaña | Quién la ve | Qué hace |
|---|---|---|
| Inicio | Admin, Asesor, Dueño | Resumen de la finca y sus ubicaciones |
| Captura de Campo | Admin, Asesor, Supervisor | Fecha + persona, varias actividades, guardar el día. CECO y rubro salen solos |
| Monitoreo Cítricos | Todos (en fincas con lotes de cítricos) | Lo que era JP_Citrus: visita árbol por árbol, índices de ácaros, semáforos de Diaphorina, áfidos, trips y antracnosis; tablero por lote; parámetros por finca y lote; importar histórico de JP_Citrus |
| Mapa | Todos | Lotes con su forma real (KMZ/KML de Google Earth) coloreados por costo, horas o días desde una labor, o semáforo de ácaros; actividades de cada lote; recorridos GPS (GPX de GPSLogger) por celular con minutos y metros en cada lote |
| Compras | Admin, Asesor, Supervisor | Compras de insumos y existencias (compras − consumos de campo) |
| Nómina y Alimentación | Admin, Asesor | Nómina del mes por persona; mercado y comidas del mes |
| Costos | Admin, Asesor, Dueño | Costo del mes por CECO → Rubro → Ubicación → Actividad, gráficos, costo por planta, CSV |
| Personal | Admin, Asesor | Personas (MAYÚSCULAS) y equipos |
| Administración | Solo Admin | Subir Catálogo y plantillas de finca; crear usuarios |

## Publicar (una sola vez)
1. **Turso**: crear 5 bases (agramori-control, agramori-catalogo, agramori-f01, -f02, -f03) y copiar URL + token de cada una.
2. **GitHub**: repositorio privado `Agramori` → "uploading an existing file" → arrastrar TODO el contenido de esta carpeta
   (incluida la carpeta `.streamlit` con `secrets.toml.ejemplo`; NUNCA un `secrets.toml` con tokens).
3. **Streamlit Cloud** → Create app → repo `Agramori`, rama `main`, archivo `app.py` → Advanced settings → Secrets:
   pegar el contenido de `secrets.toml.ejemplo` con las URL y tokens reales → Deploy.
4. Abrir la app: la primera vez pide crear el **usuario administrador**.
5. Administración → subir `plantillas/Catalogo_Maestro_v1.xlsx` → Cargar catálogo.
6. Administración → finca F01 + `Finca_La_Isabela_v4.xlsx` → Cargar finca. Repetir F02 (La Paulina) y F03 (La Llanerita).
7. Administración → crear los usuarios (supervisores, dueños) con sus fincas.

## Reglas de costeo (iguales a AGROKAHAI)
- Mano de obra = % de horas de la persona en la labor × su nómina del mes. Viaje (146) y Compensatorio (145) no llevan nómina: se reparte en sus demás labores.
- Alimentación = mercado del mes repartido por horas. La cocina entra como labor 8-COCINA en el CASINO.
- Insumos = cantidad consumida × precio promedio de compras hasta esa fecha (PEPS completo en la próxima versión).

## Archivos
`app.py` (la app) · `db.py` (conexión) · `esquema.py` (tablas) · `reglas.py` (columna vertebral) · `costos.py` (motor de costos) ·
`cargar_bases.py` (cargas; también se puede usar por cmd) · `plantillas/` (catálogo y fincas)

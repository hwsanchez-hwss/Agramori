/*
 * AGRAMORI CAMPO — "portero" de la app del celular (Netlify o Cloudflare)
 * ----------------------------------------------------------------------
 * Qué hace:
 *   1. Publica la app del celular (se instala desde el navegador y funciona sin señal).
 *   2. Revisa usuario y clave (los mismos usuarios de AGRAMORI).
 *   3. Entrega a cada usuario solo las fincas que tiene asignadas: personal, lotes,
 *      actividades, equipos, insumos, lotes de cítricos y mapas.
 *   4. Recibe lo capturado en el campo (jornales, comidas, visitas de monitoreo con GPS
 *      y recorridos) y lo guarda en la base de cada finca en Turso.
 *
 * Los tokens de Turso NUNCA salen de aquí: viven en las variables secretas del Worker.
 *
 * Variables que hay que configurar (Netlify: Site configuration → Environment variables;
 * Cloudflare: Settings → Variables and Secrets):
 *   CONTROL_URL,  CONTROL_TOKEN      → base "agramori" (usuarios y fincas)
 *   CATALOGO_URL, CATALOGO_TOKEN     → base "agramori-catalogo"
 *   FINCA_F01_URL, FINCA_F01_TOKEN   → base de la finca F01 (una pareja por finca: F02, F03...)
 *   SESSION_SECRET                   → una frase larga inventada, para firmar las sesiones
 */

const VERSION_APP = "__VERSION__";
const DIAS_SESION = 90;           // se puede trabajar sin internet hasta 90 días sin volver a ingresar
const MAX_VUELTAS = 100000;       // PBKDF2: máximo que permite Cloudflare
const ROLES_CAMPO = ["ADMIN", "ASESOR", "SUPERVISOR"];

const CONTEOS = ["ab_terminal", "at_terminal", "ab_canica", "at_canica", "ab_pinpon", "at_pinpon", "ab_tenis", "at_tenis"];
const SI_NO = ["mg_hoja", "mg_fruto", "flor", "afidos", "diaphorina", "trips", "caida_petalo_limpia", "caida_petalo_antracnosis"];
const PARAMETROS = {
  frutos_por_arbol: 4, factor_lupa: 1.8, pct_muestreo: 0.05,
  acaros_alerta: 0.30, acaros_aplicacion: 0.60, diaph_alerta: 0.001, diaph_aplicacion: 0.05,
  afidos_alerta: 0.10, afidos_aplicacion: 0.25, trips_alerta: 0.10, trips_aplicacion: 0.20,
  antrac_alerta: 0.05, antrac_aplicacion: 0.10,
};

// ======================================================================= entrada
export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (url.pathname.startsWith("/api/")) return manejarApi(request, env);
    return servirArchivo(url.pathname);
  },
};

// Entrada de los datos (/api/...). La usa Cloudflare (arriba) y también Netlify (netlify/functions/api.mjs).
export async function manejarApi(request, env) {
  try {
    return await api(request, env, new URL(request.url));
  } catch (e) {
    const status = e.status || 500;
    return json({ ok: false, error: e.publico || "Error interno del servidor", detalle: status === 500 ? String(e.message || e) : undefined }, status);
  }
}

function servirArchivo(ruta) {
  if (ruta === "/" || ruta === "/index.html") ruta = "/index.html";
  const a = ASSETS[ruta];
  if (!a) return new Response("No encontrado", { status: 404 });
  const cuerpo = a.b64 ? Uint8Array.from(atob(a.b64), (c) => c.charCodeAt(0)) : a.texto;
  const cab = { "Content-Type": a.tipo, "Cache-Control": ruta === "/sw.js" || ruta === "/index.html" ? "no-cache" : "public, max-age=86400" };
  if (ruta === "/index.html") { cab["X-Content-Type-Options"] = "nosniff"; cab["Referrer-Policy"] = "no-referrer"; }
  return new Response(cuerpo, { headers: cab });
}

async function api(request, env, url) {
  const ruta = url.pathname, m = request.method;
  if (ruta === "/api/estado" && m === "GET") return estado(env);
  if (ruta === "/api/ingresar" && m === "POST") return ingresar(request, env);
  const s = await leerSesion(request, env);
  if (ruta === "/api/catalogo" && m === "GET") return json({ ok: true, ...(await catalogo(env, s)), version: VERSION_APP });
  if (ruta === "/api/sincronizar" && m === "POST") return sincronizar(request, env, s);
  throw falla(404, "Ruta no encontrada");
}

// ======================================================================= bases
function fincasConfiguradas(env) {
  return Object.keys(env).map((k) => /^FINCA_(\w+)_URL$/.exec(k)).filter(Boolean).map((r) => r[1].toUpperCase())
    .filter((cod) => env[`FINCA_${cod}_TOKEN`]).sort();
}
function base(env, cual) {
  if (cual === "control") return { url: env.CONTROL_URL, token: env.CONTROL_TOKEN, nombre: "control" };
  if (cual === "catalogo") return { url: env.CATALOGO_URL, token: env.CATALOGO_TOKEN, nombre: "catálogo" };
  return { url: env[`FINCA_${cual}_URL`], token: env[`FINCA_${cual}_TOKEN`], nombre: "finca " + cual };
}

// Diagnóstico: abrir https://<tu-worker>/api/estado
async function estado(env) {
  const r = { app: "AGRAMORI Campo", version: VERSION_APP, session_secret: !!env.SESSION_SECRET, bases: {} };
  for (const cual of ["control", "catalogo", ...fincasConfiguradas(env)]) {
    try {
      await turso(base(env, cual), [{ sql: "SELECT 1 AS uno" }]);
      r.bases[cual] = "ok";
    } catch (e) { r.bases[cual] = "FALLA: " + (e.message || e); }
  }
  r.listo = r.session_secret && Object.values(r.bases).every((v) => v === "ok") && fincasConfiguradas(env).length > 0;
  return json(r);
}

// ======================================================================= ingresar
async function ingresar(request, env) {
  if (!env.SESSION_SECRET) throw falla(500, "Falta configurar SESSION_SECRET en el Worker");
  const d = await leerJson(request);
  const usuario = String(d.usuario || "").trim().toLowerCase();
  const clave = String(d.clave || "");
  if (!usuario || !clave) throw falla(400, "Escribe usuario y clave");
  const [filas] = await turso(base(env, "control"), [{ sql: "SELECT * FROM usuarios WHERE usuario = ?", args: [usuario] }]);
  const u = filas[0];
  if (u && u.activo === 1 && !u.clave_movil)
    throw falla(401, "Entra una vez a AGRAMORI en el PC con este usuario y luego vuelve a intentar aquí.");
  const valida = u && u.activo === 1 && (await verificarClave(clave, u.clave_movil));
  if (!valida) throw falla(401, "Usuario o clave incorrectos");
  if (!ROLES_CAMPO.includes(u.rol)) throw falla(403, "Esta app es para la captura en campo. Los dueños consultan AGRAMORI en el PC.");
  const configuradas = fincasConfiguradas(env);
  let fincas;
  if (u.rol === "ADMIN") fincas = configuradas;
  else {
    const [uf] = await turso(base(env, "control"), [{ sql: "SELECT cod_finca FROM usuario_finca WHERE usuario = ?", args: [usuario] }]);
    fincas = uf.map((x) => String(x.cod_finca).toUpperCase()).filter((c) => configuradas.includes(c));
  }
  if (!fincas.length) throw falla(403, "No tienes fincas asignadas para la app de campo");
  const exp = Math.floor(Date.now() / 1000) + DIAS_SESION * 86400;
  const s = { u: u.usuario, n: u.nombre, r: u.rol, f: fincas, exp };
  const token = await firmar(s, env.SESSION_SECRET);
  return json({ ok: true, token, usuario: { usuario: u.usuario, nombre: u.nombre, rol: u.rol }, vence: exp, ...(await catalogo(env, s)), version: VERSION_APP });
}

// ======================================================================= catálogo para el celular
async function catalogo(env, s) {
  const [acts, matriz, areas, objetivos] = await turso(base(env, "catalogo"), [
    { sql: "SELECT cod, actividad, tipo_registro, cultivos, unidad, dato_extra FROM actividades ORDER BY cod" },
    { sql: "SELECT cod, area, rubro FROM matriz" },
    { sql: "SELECT area, ceco, rubro_defecto, descripcion FROM areas" },
    { sql: "SELECT nombre_comun, cultivos FROM objetivos_fito ORDER BY nombre_comun" },
  ]);
  const [ctlFincas] = await turso(base(env, "control"), [{ sql: "SELECT cod_finca, nombre FROM fincas" }]);
  const nombres = Object.fromEntries(ctlFincas.map((f) => [String(f.cod_finca).toUpperCase(), f.nombre]));
  const fincas = [];
  for (const cod of s.f) {
    try { fincas.push(await paqueteFinca(env, cod, nombres[cod])); }
    catch (e) { fincas.push({ cod, nombre: nombres[cod] || cod, error: e.publico || "No se pudo leer esta finca" }); }
  }
  return { comun: { actividades: acts, matriz, areas, objetivos }, fincas, generado: new Date().toISOString() };
}

async function paqueteFinca(env, cod, nombre) {
  const b = base(env, cod);
  const [finca, activas, ubic, personal, equipos, productos, pol] = await turso(b, [
    { sql: "SELECT nombre FROM finca LIMIT 1" },
    { sql: "SELECT cod FROM actividades_finca WHERE usar = 'Sí'" },
    { sql: "SELECT ubicacion, area, cultivo, cultivo_cod, alias, area_ha, n_plantas FROM ubicaciones WHERE activa = 'Sí' ORDER BY area, ubicacion" },
    { sql: "SELECT persona_id, nombre, cargo FROM personal WHERE activo = 1 ORDER BY nombre" },
    { sql: "SELECT equipo, combustible FROM equipos WHERE activo = 1 ORDER BY equipo" },
    { sql: "SELECT producto, unidad FROM productos ORDER BY producto" },
    { sql: "SELECT ubicacion, parte, orden, lon, lat FROM poligonos ORDER BY ubicacion, parte, orden" },
  ]).catch(async (e) => {
    // Finca sin mapa todavía (tabla poligonos sin crear): se lee lo demás
    if (!/poligonos/i.test(e.message || "")) throw e;
    const r = await turso(b, [
      { sql: "SELECT nombre FROM finca LIMIT 1" },
      { sql: "SELECT cod FROM actividades_finca WHERE usar = 'Sí'" },
      { sql: "SELECT ubicacion, area, cultivo, cultivo_cod, alias, area_ha, n_plantas FROM ubicaciones WHERE activa = 'Sí' ORDER BY area, ubicacion" },
      { sql: "SELECT persona_id, nombre, cargo FROM personal WHERE activo = 1 ORDER BY nombre" },
      { sql: "SELECT equipo, combustible FROM equipos WHERE activo = 1 ORDER BY equipo" },
      { sql: "SELECT producto, unidad FROM productos ORDER BY producto" },
    ]);
    return [...r, []];
  });
  // Polígonos agrupados: { LOTE: [[ [lon,lat], ... ], ...partes] }
  const poligonos = {};
  for (const p of pol) {
    const l = (poligonos[p.ubicacion] ||= {});
    (l[p.parte] ||= []).push([p.lon, p.lat]);
  }
  for (const k of Object.keys(poligonos)) poligonos[k] = Object.values(poligonos[k]);

  // Cítricos: parámetros en cascada (finca → lote) y última visita de cada lote
  let citricos = [];
  const lotesCit = ubic.filter((u) => String(u.cultivo_cod || "").split(",").includes("CIT"));
  if (lotesCit.length) {
    let par = [], porLote = [], ult = [];
    try {
      [par, porLote, ult] = await turso(b, [
        { sql: "SELECT clave, valor FROM cit_parametros" },
        { sql: "SELECT ubicacion, pct_muestreo, frutos_por_arbol, factor_lupa FROM cit_lotes" },
        { sql: `SELECT v.ubicacion, v.fecha, v.pct_muestreo, COUNT(a.id) AS ev,
                       COALESCE(SUM(a.ab_terminal + a.ab_canica + a.ab_pinpon + a.ab_tenis), 0) AS sab,
                       COALESCE(SUM(a.at_terminal + a.at_canica + a.at_pinpon + a.at_tenis), 0) AS sat
                FROM cit_visitas v LEFT JOIN cit_arboles a ON a.visita_id = v.id
                WHERE v.fecha = (SELECT MAX(fecha) FROM cit_visitas x WHERE x.ubicacion = v.ubicacion)
                GROUP BY v.id ORDER BY v.ubicacion` },
      ]);
    } catch (e) { /* tablas de cítricos aún sin crear: se usan los valores por defecto */ }
    const pf = { ...PARAMETROS };
    for (const r of par) if (r.clave in pf && r.valor != null) pf[r.clave] = Number(r.valor);
    const pl = Object.fromEntries(porLote.map((r) => [r.ubicacion, r]));
    const ul = {};
    for (const r of ult) ul[r.ubicacion] = r;   // si hubo dos visitas el mismo día queda la última leída
    citricos = lotesCit.map((u) => {
      const p = { ...pf };
      const x = pl[u.ubicacion] || {};
      for (const k of ["pct_muestreo", "frutos_por_arbol", "factor_lupa"]) if (x[k] != null) p[k] = Number(x[k]);
      const v = ul[u.ubicacion];
      let ultima = null;
      if (v) {
        const campo = v.ev * p.frutos_por_arbol * p.factor_lupa;
        const umbral = campo ? (v.sab + v.sat) / campo : 0;
        ultima = { fecha: v.fecha, arboles: v.ev, umbral, nivel: nivel(umbral, p.acaros_alerta, p.acaros_aplicacion) };
      }
      return { ubicacion: u.ubicacion, plantas: Number(u.n_plantas) || 0, param: p, ultima };
    });
  }
  return {
    cod, nombre: (finca[0] && finca[0].nombre) || nombre || cod,
    activas: activas.map((a) => Number(a.cod)), ubicaciones: ubic, personal, equipos, productos, poligonos, citricos,
  };
}

function nivel(v, alerta, aplicacion) { return v >= aplicacion ? "ROJO" : v >= alerta ? "AMARILLO" : "VERDE"; }

// ======================================================================= recibir lo capturado
async function sincronizar(request, env, s) {
  const d = await leerJson(request);
  const cod = String(d.finca || "").toUpperCase();
  if (!s.f.includes(cod)) throw falla(403, "No tienes permiso para esa finca");
  const b = base(env, cod);
  const ahora = new Date().toISOString().slice(0, 19);
  const sent = [];
  const dias = Array.isArray(d.dias) ? d.dias : [];
  const visitas = Array.isArray(d.visitas) ? d.visitas : [];
  if (dias.length + visitas.length === 0) throw falla(400, "No llegó nada para guardar");
  if (dias.length > 60 || visitas.length > 10) throw falla(413, "Demasiados datos en un solo envío");

  // ---- Jornales y comidas
  const colsReg = ["fecha", "persona_id", "cod", "actividad", "ubicacion", "area", "ceco", "rubro", "descripcion",
    "hora_entrada", "hora_salida", "horas", "equipo_1", "equipo_2", "cantidad", "unidad", "producto", "cant_producto",
    "unidad_producto", "producto_2", "cant_producto_2", "unidad_producto_2", "objetivo", "observacion",
    "origen", "usuario", "creado_en", "id_movil"];
  const actualizar = colsReg.filter((c) => !["id_movil", "creado_en"].includes(c)).map((c) => `${c} = excluded.${c}`).join(", ");
  const sqlReg = `INSERT INTO registros (${colsReg.join(", ")}) VALUES (${colsReg.map(() => "?").join(", ")})
                  ON CONFLICT(id_movil) DO UPDATE SET ${actualizar}`;
  let nReg = 0;
  for (const dia of dias) {
    const fecha = fechaValida(dia.fecha);
    const pid = entero(dia.persona_id);
    if (!(pid > 0)) throw falla(400, "Día sin persona");
    for (const r of Array.isArray(dia.bloques) ? dia.bloques : []) {
      const id = texto(r.id, 64);
      if (!id) throw falla(400, "Actividad sin código");
      if (!(entero(r.cod) > 0)) throw falla(400, "Actividad sin código válido");
      if (!texto(r.ubicacion, 80)) throw falla(400, "Actividad sin ubicación");
      const horas = numero(r.horas);
      if (!(horas > 0 && horas <= 24)) throw falla(400, "Horas inválidas en una actividad");
      sent.push({ sql: sqlReg, args: [
        fecha, pid, entero(r.cod), texto(r.actividad, 120), texto(r.ubicacion, 80), texto(r.area, 40), texto(r.ceco, 60),
        texto(r.rubro, 80), texto(r.descripcion, 200), hora(r.hora_entrada), hora(r.hora_salida), horas,
        texto(r.equipo_1, 60), texto(r.equipo_2, 60), numero(r.cantidad), texto(r.unidad, 30),
        texto(r.producto, 80), numero(r.cant_producto), texto(r.unidad_producto, 20),
        texto(r.producto_2, 80), numero(r.cant_producto_2), texto(r.unidad_producto_2, 20),
        texto(r.objetivo, 80), texto(r.observacion, 500), "CELULAR", s.u, ahora, id] });
      nReg++;
    }
    if (dia.comidas !== null && dia.comidas !== undefined) {
      const c = entero(dia.comidas);
      if (!(c >= 0 && c <= 5)) throw falla(400, "Número de comidas inválido");
      sent.push({ sql: `INSERT INTO alimentacion_dia (fecha, persona_id, comidas) VALUES (?, ?, ?)
                        ON CONFLICT(fecha, persona_id) DO UPDATE SET comidas = excluded.comidas`, args: [fecha, pid, c] });
    }
  }

  // ---- Visitas de monitoreo (con árboles georreferenciados y recorrido)
  const colsArb = ["id", "visita_id", "numero_arbol", ...CONTEOS, ...SI_NO, "observaciones",
    "lat", "lon", "precision_m", "capturado_en", "punto_plan", "dist_plan_m"];
  const sqlArb = `INSERT INTO cit_arboles (${colsArb.join(", ")}) VALUES (${colsArb.map(() => "?").join(", ")})
                  ON CONFLICT(id) DO UPDATE SET ${colsArb.slice(2).map((c) => `${c} = excluded.${c}`).join(", ")}`;
  let nArb = 0;
  for (const v of visitas) {
    const id = texto(v.id, 64);
    const fecha = fechaValida(v.fecha);
    if (!id) throw falla(400, "Visita sin código");
    const pct = numero(v.pct_muestreo);
    if (pct !== null && !(pct > 0 && pct <= 1)) throw falla(400, "Porcentaje de muestreo inválido");
    const rec = v.recorrido && Array.isArray(v.recorrido.puntos) && v.recorrido.puntos.length >= 2 ? v.recorrido : null;
    const recId = rec ? "M-" + id : null;
    sent.push({ sql: `INSERT INTO cit_visitas (id, ubicacion, fecha, pct_muestreo, monitor, observaciones, origen, usuario,
                        creado_en, hora_inicio, hora_fin, recorrido_id) VALUES (?, ?, ?, ?, ?, ?, 'CELULAR', ?, ?, ?, ?, ?)
                      ON CONFLICT(id) DO UPDATE SET ubicacion = excluded.ubicacion, fecha = excluded.fecha,
                        pct_muestreo = excluded.pct_muestreo, monitor = excluded.monitor, observaciones = excluded.observaciones,
                        hora_inicio = excluded.hora_inicio, hora_fin = excluded.hora_fin, recorrido_id = excluded.recorrido_id`,
      args: [id, texto(v.ubicacion, 80), fecha, pct, texto(v.monitor, 80), texto(v.observaciones, 1000), s.u, ahora,
             texto(v.hora_inicio, 40), texto(v.hora_fin, 40), recId] });
    const arboles = Array.isArray(v.arboles) ? v.arboles : [];
    if (arboles.length > 600) throw falla(413, "Demasiados árboles en una visita");
    for (const a of arboles) {
      const n = entero(a.numero_arbol);
      if (!(n >= 1 && n <= 5000)) throw falla(400, "Número de árbol inválido");
      const fila = [id + "-" + n, id, n];
      for (const c of CONTEOS) { const x = entero(a[c] ?? 0); if (!(x >= 0 && x <= 99999)) throw falla(400, "Conteo inválido en el árbol " + n); fila.push(x); }
      for (const c of SI_NO) fila.push(a[c] ? 1 : 0);
      fila.push(texto(a.observaciones, 500), numero(a.lat), numero(a.lon), numero(a.precision_m), texto(a.capturado_en, 40),
                entero(a.punto_plan) || null, numero(a.dist_plan_m));
      sent.push({ sql: sqlArb, args: fila });
      nArb++;
    }
    // Si en el celular quitaron árboles, también se quitan aquí
    sent.push({ sql: `DELETE FROM cit_arboles WHERE visita_id = ? AND numero_arbol > ?`, args: [id, arboles.length] });
    if (rec) {
      const puntos = rec.puntos.slice(0, 20000).map((p) => [Number(p[0]), Number(p[1]), Math.round(Number(p[2]) || 0)])
        .filter((p) => isFinite(p[0]) && isFinite(p[1]));
      sent.push({ sql: `INSERT INTO recorridos (id, dispositivo, fecha, inicio, fin, km, puntos, trazo, archivo, usuario, creado_en)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'app de campo', ?, ?)
                        ON CONFLICT(id) DO UPDATE SET fin = excluded.fin, km = excluded.km, puntos = excluded.puntos, trazo = excluded.trazo`,
        args: [recId, "MONITOREO · " + (texto(v.monitor, 60) || s.n), fecha, texto(rec.inicio, 40), texto(rec.fin, 40),
               numero(rec.km), puntos.length, JSON.stringify(puntos), s.u, ahora] });
      sent.push({ sql: "DELETE FROM recorrido_lotes WHERE recorrido_id = ?", args: [recId] });
      for (const [lote, x] of Object.entries(rec.lotes || {}).slice(0, 50))
        sent.push({ sql: "INSERT INTO recorrido_lotes (recorrido_id, ubicacion, minutos, metros) VALUES (?, ?, ?, ?)",
          args: [recId, texto(lote, 80), numero(x.minutos), numero(x.metros)] });
    }
  }
  await turso(b, sent);
  return json({ ok: true, actividades: nReg, arboles: nArb, visitas: visitas.length, recibido_en: new Date().toISOString() });
}

// ======================================================================= Turso (API HTTP oficial /v2/pipeline)
async function turso(b, sentencias) {
  if (!b.url || !b.token) throw falla(500, `Falta configurar la base ${b.nombre} en el Worker`);
  const url = b.url.trim().replace(/^libsql:\/\//, "https://").replace(/\/+$/, "");
  const escribe = sentencias.some((x) => /^\s*(INSERT|UPDATE|DELETE)/i.test(x.sql));
  const stmt = (x) => ({ sql: x.sql, args: (x.args || []).map(valorTurso) });
  let cuerpo;
  if (escribe) {
    // Escrituras en un solo lote: cada paso corre solo si el anterior salió bien; si algo falla, se deshace todo
    const pasos = [{ stmt: { sql: "BEGIN" } }];
    sentencias.forEach((x) => pasos.push({ stmt: stmt(x), condition: { type: "ok", step: pasos.length - 1 } }));
    const ultimo = pasos.length - 1;
    pasos.push({ stmt: { sql: "COMMIT" }, condition: { type: "ok", step: ultimo } });
    pasos.push({ stmt: { sql: "ROLLBACK" }, condition: { type: "not", cond: { type: "ok", step: ultimo + 1 } } });
    cuerpo = { requests: [{ type: "batch", batch: { steps: pasos } }, { type: "close" }] };
  } else {
    cuerpo = { requests: [...sentencias.map((x) => ({ type: "execute", stmt: stmt(x) })), { type: "close" }] };
  }
  const r = await fetch(url + "/v2/pipeline", {
    method: "POST",
    headers: { Authorization: "Bearer " + b.token.trim(), "Content-Type": "application/json" },
    body: JSON.stringify(cuerpo),
  });
  if (!r.ok) {
    const t = await r.text();
    const e = new Error(`Turso (${b.nombre}) respondió ${r.status}: ${t.slice(0, 200)}`);
    e.publico = r.status === 401 ? `El token de la base ${b.nombre} no es válido` : "No se pudo hablar con la base de datos";
    e.status = 502;
    throw e;
  }
  const datos = await r.json();
  const aFilas = (R) => R.rows.map((fila) => Object.fromEntries(R.cols.map((c, j) => [c.name, valorJs(fila[j])])));
  const errorBase = (msg) => { const e = new Error(msg || "Error de base de datos"); e.publico = "La base de datos rechazó un dato"; e.status = 500; return e; };
  if (escribe) {
    const res = datos.results[0];
    if (res.type !== "ok") throw errorBase(res.error && res.error.message);
    const { step_results, step_errors } = res.response.result;
    const err = step_errors.find((x) => x);
    if (err) throw errorBase(err.message);
    return step_results.slice(1, sentencias.length + 1).map((R) => (R ? aFilas(R) : []));
  }
  return datos.results.slice(0, sentencias.length).map((res) => {
    if (res.type !== "ok") throw errorBase(res.error && res.error.message);
    return aFilas(res.response.result);
  });
}
function valorTurso(v) {
  if (v === null || v === undefined || (typeof v === "number" && !isFinite(v))) return { type: "null" };
  if (typeof v === "number") return Number.isInteger(v) ? { type: "integer", value: String(v) } : { type: "float", value: v };
  if (typeof v === "boolean") return { type: "integer", value: v ? "1" : "0" };
  return { type: "text", value: String(v) };
}
function valorJs(v) {
  if (!v || v.type === "null") return null;
  if (v.type === "integer" || v.type === "float") return Number(v.value);
  return v.value;
}

// ======================================================================= seguridad
const enc = new TextEncoder();
const b64 = (bytes) => btoa(String.fromCharCode(...bytes));
const deB64 = (s) => Uint8Array.from(atob(s), (c) => c.charCodeAt(0));
const b64url = (bytes) => b64(bytes).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
const deB64url = (s) => deB64(s.replace(/-/g, "+").replace(/_/g, "/") + "===".slice((s.length + 3) % 4));

async function verificarClave(clave, guardado) {
  const p = String(guardado || "").split("$");
  if (p.length !== 4 || p[0] !== "pbkdf2_sha256") return false;
  const vueltas = Number(p[1]);
  if (!(vueltas > 0 && vueltas <= MAX_VUELTAS)) return false;
  const llave = await crypto.subtle.importKey("raw", enc.encode(clave), "PBKDF2", false, ["deriveBits"]);
  const bits = new Uint8Array(await crypto.subtle.deriveBits({ name: "PBKDF2", hash: "SHA-256", salt: deB64(p[2]), iterations: vueltas }, llave, 256));
  const esperado = deB64(p[3]);
  if (bits.length !== esperado.length) return false;
  let dif = 0;
  for (let i = 0; i < bits.length; i++) dif |= bits[i] ^ esperado[i];
  return dif === 0;
}
async function llaveHmac(secreto) {
  return crypto.subtle.importKey("raw", enc.encode(secreto), { name: "HMAC", hash: "SHA-256" }, false, ["sign", "verify"]);
}
async function firmar(datos, secreto) {
  const cuerpo = b64url(enc.encode(JSON.stringify(datos)));
  const firma = new Uint8Array(await crypto.subtle.sign("HMAC", await llaveHmac(secreto), enc.encode(cuerpo)));
  return cuerpo + "." + b64url(firma);
}
async function leerSesion(request, env) {
  if (!env.SESSION_SECRET) throw falla(500, "Falta configurar SESSION_SECRET en el Worker");
  const h = request.headers.get("Authorization") || "";
  const [cuerpo, firma] = (h.startsWith("Bearer ") ? h.slice(7) : "").split(".");
  if (!cuerpo || !firma) throw falla(401, "Sesión no válida: vuelve a ingresar");
  const ok = await crypto.subtle.verify("HMAC", await llaveHmac(env.SESSION_SECRET), deB64url(firma), enc.encode(cuerpo));
  if (!ok) throw falla(401, "Sesión no válida: vuelve a ingresar");
  const s = JSON.parse(new TextDecoder().decode(deB64url(cuerpo)));
  if (!s.exp || s.exp < Date.now() / 1000) throw falla(401, "Tu sesión venció: vuelve a ingresar (tus datos no se pierden)");
  return s;
}

// ======================================================================= utilidades
function json(obj, status = 200) {
  return new Response(JSON.stringify(obj), { status, headers: { "Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store" } });
}
function falla(status, mensaje) { const e = new Error(mensaje); e.status = status; e.publico = mensaje; return e; }
async function leerJson(request) { try { return await request.json(); } catch { throw falla(400, "Datos mal formados"); } }
function texto(v, max) { if (v === null || v === undefined || v === "") return null; return String(v).slice(0, max); }
function entero(v) { const n = Number(v); return Number.isInteger(n) ? n : NaN; }
function numero(v) { if (v === null || v === undefined || v === "") return null; const n = Number(v); return isFinite(n) ? n : null; }
function fechaValida(f) { const t = texto(f, 10); if (!/^\d{4}-\d{2}-\d{2}$/.test(t || "")) throw falla(400, "Fecha inválida"); return t; }
function hora(h) { const t = texto(h, 5); return /^\d{2}:\d{2}$/.test(t || "") ? t : null; }

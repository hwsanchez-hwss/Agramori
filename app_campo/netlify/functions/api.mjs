// Netlify: atiende /api/* con el mismo código del servidor (servidor.js).
// construir.mjs deja en generado/ una copia con el número de versión.
import { manejarApi } from "../../generado/servidor.mjs";

export default async (request) => manejarApi(request, process.env);

export const config = { path: "/api/*" };

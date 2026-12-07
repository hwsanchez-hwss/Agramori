// Netlify corre este archivo en cada publicación (ver netlify.toml):
// copia la app del celular a dist/ y el servidor a generado/, con el número de versión.
import { mkdirSync, readdirSync, readFileSync, writeFileSync, copyFileSync, rmSync } from "node:fs";

const d = new Date(Date.now() - 5 * 3600 * 1000);   // hora de Colombia
const version = d.toISOString().slice(0, 16).replace("T", "-").replace(/:/g, "").replace(/-(\d{2})-(\d{2})-/, ".$1.$2-");
rmSync("dist", { recursive: true, force: true });
mkdirSync("dist", { recursive: true });
mkdirSync("generado", { recursive: true });
for (const f of readdirSync("publico")) {
  if (/\.(html|js|webmanifest)$/.test(f)) writeFileSync("dist/" + f, readFileSync("publico/" + f, "utf8").replaceAll("__VERSION__", version));
  else copyFileSync("publico/" + f, "dist/" + f);
}
writeFileSync("generado/servidor.mjs", readFileSync("servidor.js", "utf8").replaceAll("__VERSION__", version));
console.log("AGRAMORI Campo listo para Netlify — versión " + version);

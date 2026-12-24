// Lädt ein Modul der Oberfläche für eine Probe in Node, übersetzt wie im Bau (TypeScript, Runen).
import { after } from "node:test";
import { createServer } from "vite";

const server = await createServer({ server: { middlewareMode: true, watch: null, hmr: false, ws: false }, appType: "custom",
                                    logLevel: "error", optimizeDeps: { noDiscovery: true, include: [] } });
after(() => server.close());

export const laden = (pfad) => server.ssrLoadModule(pfad);

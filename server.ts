// FKit GUI server: serves index.html and runs the scripts in functions/.
// Start with `fk gui` (or `bun server.ts`). Listens on 127.0.0.1 only.
import { stat } from "node:fs/promises";
import { dirname, join } from "node:path";
import { homedir } from "node:os";
import { loadFunctions, FUNCTIONS } from "./lib/functions.ts";
const PALETTE = join(import.meta.dir, "apps", "fkit", "palette.html");

const HOME = import.meta.dir;
const PORT = Number(process.env.FK_PORT ?? 4747);
const URL_BASE = `http://localhost:${PORT}`;
const OUTPUTS = new Set<string>(); // paths functions returned this session: the only files /api/file serves
const ENV = { ...process.env, PATH: `/opt/homebrew/bin:/usr/local/bin:${homedir()}/.local/bin:${process.env.PATH ?? ""}` };

// ---- helpers ---------------------------------------------------------------
const json = (data: unknown, status = 200) => Response.json(data, { status });

async function sh(cmd: string[]) {
  const p = Bun.spawn(cmd, { stdout: "pipe", stderr: "pipe", env: ENV });
  const out = await new Response(p.stdout).text();
  return { code: await p.exited, out: out.trim() };
}

function killTree(pid: number) {
  // fk runs a bash function that starts ffmpeg or python: stop every descendant, deepest first.
  const kids = new TextDecoder().decode(Bun.spawnSync(["pgrep", "-P", String(pid)]).stdout)
    .split("\n").filter(Boolean).map(Number);
  for (const k of kids) killTree(k);
  try { process.kill(pid, "SIGTERM"); } catch {}
}

// ---- running a function, streaming its output ----------------------------------
async function runFn(body: any, signal: AbortSignal): Promise<Response> {
  const fn = (await loadFunctions()).find((t) => t.name === body?.fn);
  if (!fn) return json({ error: "unknown function" }, 400);

  // Expand a leading ~ like a shell would (the GUI passes paths verbatim).
  const expand = (s: string) => s.replace(/^~(?=\/|$)/, homedir());
  const args: string[] = [];
  for (const o of fn.opts) {
    const v = expand(String(body.opts?.[o.flag] ?? "").trim());
    if (v && o.choices && !o.choices.includes(v)) return json({ error: `${o.label}: must be one of ${o.choices.join(", ")}` }, 400);
    if (v) args.push(o.flag, v);
  }
  for (const f of fn.flags) if (body.flags?.includes(f.flag)) args.push(f.flag);
  const input = expand(String(body.input ?? "").trim());
  if (input) args.push(input);

  // Through fk, so the GUI gets the same input/return contracts as the shell; FK_LOG keeps
  // the full log (with its "output:" line) on stdout.
  const proc = Bun.spawn([join(HOME, "fk"), fn.name, ...args], {
    cwd: homedir(), env: { ...ENV, FK_LOG: "1" }, stdout: "pipe", stderr: "pipe",
  });
  const stop = () => killTree(proc.pid);
  signal.addEventListener("abort", stop);

  let log = "";
  const stream = new ReadableStream<Uint8Array>({
    async start(ctrl) {
      const dec = new TextDecoder();
      const pump = async (s: ReadableStream<Uint8Array>) => { for await (const c of s) { log += dec.decode(c, { stream: true }); ctrl.enqueue(c); } };
      await Promise.all([pump(proc.stdout), pump(proc.stderr)]);
      const code = await proc.exited;
      signal.removeEventListener("abort", stop);
      for (const m of log.matchAll(/^output: (.+)$/gm)) OUTPUTS.add(m[1].trim());
      try {
        ctrl.enqueue(new TextEncoder().encode(`\n[exit ${code}]\n`));
        ctrl.close();
      } catch {} // client already gone
    },
    cancel: stop,
  });
  return new Response(stream, {
    headers: { "Content-Type": "text/plain; charset=utf-8", "X-Content-Type-Options": "nosniff" },
  });
}

// ---- server ----------------------------------------------------------------
async function handle(req: Request): Promise<Response> {
  const url = new URL(req.url);
  // Only this machine's browser, only this page: block DNS rebinding and
  // cross-site requests (other sites can't send the custom header without CORS).
  const host = req.headers.get("host") ?? "";
  if (host !== `localhost:${PORT}` && host !== `127.0.0.1:${PORT}`) return new Response("forbidden", { status: 403 });
  if (req.method === "POST" && req.headers.get("x-fkit") !== "1") return new Response("forbidden", { status: 403 });

  if (req.method === "GET" && url.pathname === "/") return new Response(Bun.file(join(HOME, "index.html")));
  if (req.method === "GET" && url.pathname === "/palette") return new Response(Bun.file(PALETTE), { headers: { "Cache-Control": "no-store" } });
  // the page's version: it reloads itself when the file changed since it loaded
  if (req.method === "GET" && url.pathname === "/api/palette-version") return json({ v: (await stat(PALETTE)).mtimeMs });
  if (req.method === "GET" && url.pathname === "/api/functions") return json(await loadFunctions());
  if (req.method === "GET" && url.pathname === "/api/file") { // previews: only files a function returned
    const p = url.searchParams.get("path") ?? "";
    return OUTPUTS.has(p) ? new Response(Bun.file(p)) : new Response("not found", { status: 404 });
  }
  if (req.method !== "POST") return new Response("not found", { status: 404 });

  const body = await req.json().catch(() => ({}));
  switch (url.pathname) {
    case "/api/run":
      return runFn(body, req.signal);
    case "/api/pick": { // native macOS dialog; kind = video | file | folder
      const choose =
        body.kind === "folder" ? 'choose folder with prompt "Choose a folder"'
        : body.kind === "file" ? 'choose file with prompt "Choose a file"'
        : body.kind === "json" ? 'choose file of type {"public.json"} with prompt "Choose a JSON file"'
        : body.kind === "image" ? 'choose file of type {"public.image"} with prompt "Choose an image"'
        : body.kind === "csv" ? 'choose file of type {"public.comma-separated-values-text"} with prompt "Choose a CSV file"'
        : body.kind === "video" ? 'choose file of type {"public.movie"} with prompt "Choose a video"'
        : `choose file with prompt "Choose a ${String(body.kind).replace(/[^a-z-]/g, "")}"`;
      // Open the dialog next to `near` (e.g. the input video) when it exists.
      // The path goes in as an argument, never spliced into the script.
      const near = String(body.near ?? "").trim().replace(/^~(?=\/|$)/, homedir());
      let start = "";
      for (const c of near ? [near, dirname(near)] : []) {
        if ((await stat(c).catch(() => null))?.isDirectory()) { start = c; break; }
      }
      const script = [
        "on run argv",
        "  if (count of argv) > 0 then",
        `    return POSIX path of (${choose} default location ((POSIX file (item 1 of argv)) as alias))`,
        "  end if",
        `  return POSIX path of (${choose})`,
        "end run",
      ];
      const r = await sh(["osascript", ...script.flatMap((l) => ["-e", l]), ...(start ? [start] : [])]);
      const path = r.code === 0 && r.out ? r.out.replace(/(.)\/$/, "$1") : null;
      return json({ path });
    }
    case "/api/reveal": { // show an output file or folder in Finder
      const p = String(body.path ?? "");
      const s = await stat(p).catch(() => null);
      if (!s) return json({ error: "not found" }, 404);
      await sh(s.isDirectory() ? ["open", p] : ["open", "-R", p]);
      return json({ ok: true });
    }
    case "/api/kind": { // what a dropped path is: folder, or a file and its extension
      const p = String(body.path ?? "").replace(/^~(?=\/|$)/, homedir());
      const s = await stat(p).catch(() => null);
      return json(s ? { path: p, folder: s.isDirectory(), ext: s.isDirectory() ? "" : (p.split("/").pop()!.includes(".") ? p.split(".").pop()!.toLowerCase() : "") } : { path: p, missing: true });
    }
    case "/api/open": { // open with the default app
      const p = String(body.path ?? "");
      if (!(await stat(p).catch(() => null))) return json({ error: "not found" }, 404);
      await sh(["open", p]);
      return json({ ok: true });
    }
    case "/api/open-functions":
      await sh(["open", FUNCTIONS]);
      return json({ ok: true });
  }
  return new Response("not found", { status: 404 });
}

try {
  Bun.serve({ hostname: "127.0.0.1", port: PORT, idleTimeout: 0, fetch: handle });
} catch (e: any) {
  if (e?.code !== "EADDRINUSE") throw e;
  console.log(`FKit is already running at ${URL_BASE}`);
  if (!process.env.FK_NO_OPEN) Bun.spawnSync(["open", URL_BASE]);
  process.exit(0);
}
console.log(`FKit running at ${URL_BASE}  (Ctrl+C to stop)`);
if (!process.env.FK_NO_OPEN) Bun.spawnSync(["open", URL_BASE]);

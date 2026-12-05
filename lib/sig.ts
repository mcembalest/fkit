// fk sig [tool...]       print tool signatures:  name  input -> returns
// fk check tool tool...  check that each tool's return fits the next tool's input
import { loadTools, fits, type Tool } from "./tools.ts";

const [cmd, ...args] = process.argv.slice(2);
const tools = await loadTools();
const byName = new Map(tools.map((t) => [t.name, t]));

function get(name: string): Tool {
  const t = byName.get(name);
  if (!t) { console.error(`no such tool: ${name} (run 'fk' to list)`); process.exit(1); }
  return t;
}

if (cmd === "sig") {
  const picked = args.length ? args.map(get) : tools;
  const w = Math.max(...picked.map((t) => t.name.length));
  for (const t of picked) console.log(`${t.name.padEnd(w)}  ${t.input} -> ${t.returns || "?"}`);
} else if (cmd === "check") {
  if (args.length < 2) { console.error("usage: fk check tool tool..."); process.exit(1); }
  const chain = args.map(get);
  let ok = true;
  for (let i = 0; i + 1 < chain.length; i++) {
    const a = chain[i], b = chain[i + 1];
    const good = fits(a.returns, b.input);
    ok &&= good;
    const why = !a.returns ? `${a.name} declares no '# returns:'` : good ? "ok" : `${a.returns} is not a ${b.input}`;
    console.log(`${a.name} -> ${b.name}: ${why}`);
  }
  if (ok) console.log(`${chain[0].name} | ... | ${chain.at(-1)!.name} : ${chain[0].input} -> ${chain.at(-1)!.returns || "?"}`);
  process.exit(ok ? 0 : 1);
} else {
  console.error("usage: fk sig [tool...] | fk check tool tool...");
  process.exit(1);
}

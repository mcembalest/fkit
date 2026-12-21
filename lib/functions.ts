// Fn signatures: parsed from the header comments of functions/*.sh (see template.sh).
// Shared by `fk sig` and `fk check`.
import { readdir } from "node:fs/promises";
import { join } from "node:path";

export type Opt = { flag: string; label: string; default: string; choices?: string[]; pick?: "folder" | "file" };
export type Flag = { flag: string; label: string };
export type Fn = { name: string; desc: string; input: string; from?: string; old?: string; returns: string; effect?: string; opts: Opt[]; flags: Flag[] };

export const FUNCTIONS = join(import.meta.dir, "..", "functions");

export function parseFunction(file: string, text: string): Fn {
  const t: Fn = { name: file.replace(/\.sh$/, ""), desc: "", input: "file", returns: "", opts: [], flags: [] };
  for (const line of text.split("\n")) {
    if (!line.startsWith("#")) {
      if (line.trim()) break;
      continue;
    }
    const m = line.match(/^#\s*(desc|input|from|old|returns|effect|opt|flag|dir|file):\s*(.*)$/);
    if (!m) continue;
    const rest = m[2].trim();
    const p = rest.split("|").map((s) => s.trim());
    if (m[1] === "desc") t.desc = `${t.desc} ${rest}`.trim();
    else if (m[1] === "input") t.input = rest;
    else if (m[1] === "from") t.from = rest;
    else if (m[1] === "old") t.old = rest;
    else if (m[1] === "returns") t.returns = rest;
    else if (m[1] === "effect") t.effect = rest;
    else if (m[1] === "opt") {
      const choices = (p[3] ?? "").split(",").map((s) => s.trim()).filter(Boolean);
      t.opts.push({ flag: p[0], label: p[1] || p[0], default: p[2] ?? "", ...(choices.length && { choices }) });
    }
    else if (m[1] === "dir" || m[1] === "file")
      t.opts.push({ flag: p[0], label: p[1] || p[0], default: p[2] ?? "", pick: m[1] === "dir" ? "folder" : "file" });
    else t.flags.push({ flag: p[0], label: p[1] || p[0] });
  }
  return t;
}

export async function loadFunctions(): Promise<Fn[]> {
  const names = (await readdir(FUNCTIONS)).filter((n) => n.endsWith(".sh")).sort();
  return Promise.all(names.map(async (n) => parseFunction(n, await Bun.file(join(FUNCTIONS, n)).text())));
}

// Types are words, refined with "/": json/metrics is a json, which is a file.
// "same" in a return type is the type it was given: "same" gives it back, "folder/chunks/same" holds its pieces.
export const returned = (t: Fn, given: string) =>
  given.split("|").map((g) => t.returns.split("/").map((p) => (p === "same" ? g : p)).join("/")).join("|");
// A value of type `have` can be passed where `want` is expected when `want` is `have`
// or one of its prefixes; `file` takes anything that is a path to a file
// (not a folder, and not `text`, which is data on stdout rather than a path).
// A function may take several types (video|csv|file); a value with several possible types fits if any does.
export function fits(have: string, want: string): boolean {
  if (!have || !want) return false;
  if (have.includes("|") || want.includes("|"))
    return have.split("|").some((h) => want.split("|").some((w) => fits(h, w)));
  if (have === want || have.startsWith(want + "/")) return true;
  const base = have.split("/")[0];
  return want === "file" && base !== "folder" && base !== "text";
}

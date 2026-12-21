// bun test lib/   (or: fk verify) — every function's header is well formed.
import { expect, test } from "bun:test";
import { fits, loadFunctions, parseFunction, returned } from "./functions.ts";

const fns = await loadFunctions();

test("every function declares input and returns", () => {
  for (const t of fns) expect([t.name, !!t.input, !!t.returns]).toEqual([t.name, true, true]);
});

test("every option's default is one of its choices", () => {
  for (const t of fns) for (const o of t.opts)
    if (o.choices && o.default) expect([t.name, o.flag, o.choices.includes(o.default)]).toEqual([t.name, o.flag, true]);
});

test("no function declares the same flag twice", () => {
  for (const t of fns) {
    const flags = [...t.opts.map((o) => o.flag), ...t.flags.map((f) => f.flag)];
    expect([t.name, new Set(flags).size]).toEqual([t.name, flags.length]);
  }
});

test("types: a refinement fits its base; every non-folder path fits file; text is not a path", () => {
  const cases: [string, string, boolean][] = [
    ["json/metrics", "json", true], ["json", "json/metrics", false], ["csv", "file", true],
    ["file", "csv", false], ["folder", "file", false], ["text/json", "text", true], ["text", "file", false]];
  for (const [have, want, ok] of cases) expect([have, want, fits(have, want)]).toEqual([have, want, ok]);
});

test("types: a function may take several; returns same gives back what it was given", () => {
  expect(fits("csv", "video|csv|file")).toBe(true);
  expect(fits("folder/chunks", "video|csv|file")).toBe(false);
  expect(fits("folder/chunks", "folder/chunks|video")).toBe(true);
  expect(returned({ returns: "same" } as any, "csv")).toBe("csv");
  expect(returned({ returns: "folder/chunks/same" } as any, "video")).toBe("folder/chunks/video");
});

test("effect header: parses optional # effect: tag", () => {
  const f = parseFunction("net.sh", "#!/usr/bin/env bash\n# input: file\n# returns: json\n# effect: network\n");
  expect(f.effect).toBe("network");
  const g = parseFunction("pure.sh", "#!/usr/bin/env bash\n# input: file\n# returns: json\n");
  expect(g.effect).toBeUndefined();
});

// bun test lib/   (or: fk verify) — fk's own behavior, on two small functions made here (FK_FUNCTIONS),
// so these tests don't depend on which functions the kit holds.
// Runs fk with /bin/bash, the bash 3.2 that macOS ships, which fk must keep working on.
import { afterAll, expect, test } from "bun:test";
import { chmodSync, existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const dir = mkdtempSync(join(tmpdir(), "fk-test-"));
const fns = join(dir, ".functions");
mkdirSync(fns);
writeFileSync(join(dir, "x.txt"), "hello\nworld\n");
mkdirSync(join(dir, "d"));
afterAll(() => rmSync(dir, { recursive: true, force: true }));

function fn(name: string, body: string) {
  writeFileSync(join(fns, name + ".sh"), body); chmodSync(join(fns, name + ".sh"), 0o755);
}
// count: file -> text, with a choice option
fn("count", `#!/usr/bin/env bash
# desc: Count lines or bytes of a file.
# input: file
# returns: text
# opt:  -a | Count | lines | lines,bytes
set -euo pipefail
a=lines
while getopts "a:h" o; do case $o in a) a=$OPTARG ;; *) echo "usage: count [-a lines|bytes] file" >&2; exit 1 ;; esac; done
shift $((OPTIND - 1)); in=\${1:?usage: count [-a lines|bytes] file}
[ -f "$in" ] || { echo "no such file: $in" >&2; exit 1; }
if [ "$a" = bytes ]; then wc -c < "$in" | tr -d ' '; else wc -l < "$in" | tr -d ' '; fi
`);
// copy: file -> file, refuses to overwrite
fn("copy", `#!/usr/bin/env bash
# desc: Copy a file (never over an existing one).
# input: file
# returns: file
# opt:  -o | Output |
set -euo pipefail
out=""
while getopts "o:h" o; do case $o in o) out=$OPTARG ;; *) echo "usage: copy [-o out] file" >&2; exit 1 ;; esac; done
shift $((OPTIND - 1)); in=\${1:?usage: copy [-o out] file}
[ -f "$in" ] || { echo "no such file: $in" >&2; exit 1; }
out=\${out:-$in.copy}
[ ! -e "$out" ] || { echo "exists: $out" >&2; exit 1; }
cp "$in" "$out"; echo "output: $out"
`);

const FK = join(import.meta.dir, "..", "fk");
function sh(line: string) {
  const p = Bun.spawnSync(["/bin/bash", "-c", `fk() { /bin/bash "$FK" "$@"; }; ${line}`],
    { cwd: dir, env: { ...process.env, FK, FK_FUNCTIONS: fns, FK_CALLS: `${dir}/calls/calls.jsonl` }, stdin: "ignore" });
  return { code: p.exitCode, out: p.stdout.toString(), err: p.stderr.toString() };
}

test("options work before or after the input", () => {
  expect(sh("fk count -a bytes x.txt").out.trim()).toBe("12");
  expect(sh("fk count x.txt -a bytes").out.trim()).toBe("12");
});

test("an unknown option, a missing value or a second input is an error, not ignored", () => {
  for (const line of ["fk count x.txt -z", "fk count x.txt -a", "fk count x.txt x.txt", "fk copy x.txt -o"])
    expect([line, sh(line).code]).toEqual([line, 1]);
});

test("no arguments: the function's usage, not a bash error", () => {
  const r = sh("fk count");
  expect(r.code).toBe(1);
  expect(r.err).toContain("usage");
});

test("the wrong kind of input breaks the contract (exit 2)", () => {
  expect(sh("fk copy d").code).toBe(2);
});

test("piped, a path-returning function prints only the path; '-' reads it", () => {
  expect(sh("fk copy x.txt | cat").out).toBe("x.txt.copy\n");
  const r = sh("fk copy -o p.txt x.txt | fk copy - -o e.txt");
  expect([r.code, r.out]).toEqual([0, "e.txt\n"]);
  expect(existsSync(join(dir, "e.txt"))).toBe(true);
});

test("with no input, a pipe on stdin is the input; no pipe means no input", () => {
  const r = sh("fk copy -o q.txt x.txt | fk copy -o f.txt");
  expect([r.code, r.out]).toEqual([0, "f.txt\n"]);
  expect(sh("fk count").err).toContain("usage");                     // stdin not a pipe: nothing read
});

test("a link named after a function runs it as a plain command", () => {
  const r = sh(`FK_BIN="$PWD/bin" fk env && PATH="$PWD/bin:$PATH" count -a bytes x.txt`);
  expect(r.out.trim().split("\n").pop()).toBe("12");
});

test("failures propagate through fk and through pipes", () => {
  expect(sh("fk copy p.txt -o e.txt").code).toBe(1);                 // e.txt exists: the function's own exit code
  expect(sh("fk copy p.txt -o e.txt | cat").out).toBe("");
  expect(sh("set -o pipefail; fk copy nope | fk copy -").code).not.toBe(0);
  expect(sh("fk count - </dev/null").code).toBe(1);                  // '-' with nothing on stdin
});

test("every call is recorded; the log page links an output to the call that used it", async () => {
  sh("fk copy -o r1.txt x.txt | fk copy -o r2.txt");
  const calls = join(dir, "calls", "calls.jsonl");
  for (let i = 0; i < 100 && !(existsSync(calls) && readFileSync(calls, "utf8").includes("r2.txt")); i++) await Bun.sleep(100);
  const page = Bun.spawnSync([join(import.meta.dir, "calls.py"), "page"], { env: { ...process.env, FK_CALLS: calls } });
  const doc = readFileSync(page.stdout.toString().trim(), "utf8");
  expect(doc).toContain("r2.txt");
  expect(doc).toMatch(/← copy/);                                     // r2's input came from the call that made r1.txt
});

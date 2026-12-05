// bun test lib/   (or: fk verify) — fk's own behavior, on real tools (checksum, archive, unarchive).
// Runs fk with /bin/bash, the bash 3.2 that macOS ships, which fk must keep working on.
import { afterAll, expect, test } from "bun:test";
import { existsSync, mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const dir = mkdtempSync(join(tmpdir(), "fk-test-"));
writeFileSync(join(dir, "x.txt"), "hello\n");
mkdirSync(join(dir, "d"));
writeFileSync(join(dir, "d", "a.txt"), "a\n");
afterAll(() => rmSync(dir, { recursive: true, force: true }));

const FK = join(import.meta.dir, "..", "fk");
function sh(line: string) {
  const p = Bun.spawnSync(["/bin/bash", "-c", `fk() { /bin/bash "$FK" "$@"; }; ${line}`],
    { cwd: dir, env: { ...process.env, FK }, stdin: "ignore" });
  return { code: p.exitCode, out: p.stdout.toString(), err: p.stderr.toString() };
}
const MD5 = "b1946ac92492d2347c6235b4d2611184";   // md5 of "hello\n"

test("options work before or after the input", () => {
  expect(sh("fk checksum -a md5 x.txt").out.trim()).toBe(MD5);
  expect(sh("fk checksum x.txt -a md5").out.trim()).toBe(MD5);
});

test("an unknown option, a missing value or a second input is an error, not ignored", () => {
  for (const line of ["fk checksum x.txt -z", "fk checksum x.txt -a", "fk checksum x.txt x.txt", "fk archive d -o"])
    expect([line, sh(line).code]).toEqual([line, 1]);
});

test("no arguments: the tool's usage, not a bash error", () => {
  const r = sh("fk checksum");
  expect(r.code).toBe(1);
  expect(r.err).toContain("usage");
});

test("the wrong kind of input breaks the contract (exit 2)", () => {
  expect(sh("fk archive x.txt").code).toBe(2);
});

test("piped, a path-returning tool prints only the path; '-' reads it", () => {
  expect(sh("fk archive d | cat").out).toBe("d.zip\n");
  const r = sh("fk archive -o p.zip d | fk unarchive - -o e");
  expect([r.code, r.out]).toEqual([0, "e\n"]);
  expect(existsSync(join(dir, "e", "d", "a.txt"))).toBe(true);
});

test("failures propagate through fk and through pipes", () => {
  expect(sh("fk unarchive p.zip -o e").code).toBe(1);                 // e exists: the tool's own exit code
  expect(sh("fk unarchive p.zip -o e | cat").out).toBe("");
  expect(sh("set -o pipefail; fk archive nope | fk unarchive -").code).not.toBe(0);
  expect(sh("fk checksum - </dev/null").code).toBe(1);                 // '-' with nothing on stdin
});

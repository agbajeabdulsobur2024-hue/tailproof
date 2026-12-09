/**
 * Resolve hook for `node --test` on web/lib tests (no framework).
 *
 * Node's TypeScript type-stripping resolves `./foo.ts` but NOT the
 * extensionless `./foo` that the project's tsconfig
 * (`moduleResolution: bundler`) requires in source files. This hook
 * maps an extensionless relative specifier to its `.ts` source when
 * that file exists, and otherwise defers to the default resolver.
 * Runtime-only: it changes no source file and no build behaviour.
 *
 * Used via the sibling `test-hooks.mjs`:
 *   node --import ./lib/test-hooks.mjs --test lib/unknowns.test.mjs
 */
import { existsSync } from "node:fs";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

export async function resolve(specifier, context, nextResolve) {
  if (
    (specifier.startsWith("./") || specifier.startsWith("../")) &&
    !/\.[a-zA-Z]+$/.test(specifier)
  ) {
    const parentPath = fileURLToPath(context.parentURL);
    const candidate = path.resolve(
      path.dirname(parentPath),
      `${specifier}.ts`,
    );
    if (existsSync(candidate)) {
      return { url: pathToFileURL(candidate).href, shortCircuit: true };
    }
  }
  return nextResolve(specifier, context);
}

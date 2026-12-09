/**
 * Entry point for the `node --test` resolve hook (see
 * `test-resolve-hooks.mjs`). Imported with:
 *   node --import ./lib/test-hooks.mjs --test lib/unknowns.test.mjs
 * (run from web/).
 */
import { register } from "node:module";

register("./test-resolve-hooks.mjs", import.meta.url);

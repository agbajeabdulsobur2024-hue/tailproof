"""Every same-origin /api/* path the browser fetches in
web/lib/api.ts must have a Next.js rewrite in web/next.config.ts,
or it 404s in Next.js and never reaches FastAPI (live defect:
watch-rules preview, 13 Dec 2026)."""

import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent


def _api_paths():
    text = (ROOT / "web/lib/api.ts").read_text()
    paths = set()
    for literal in re.findall(r'["`](\/api\/[^"`\s]*)["`]', text):
        if "serverApiBase" in literal:
            continue
        path = literal.split("?")[0]
        # Template segments become single-segment params; a
        # trailing ${suffix...} is a query-string suffix.
        path = re.sub(r"\$\{suffix[^}]*\}", "", path)
        path = re.sub(r"\$\{[^}]*\}", ":param", path)
        paths.add(path.rstrip("/") or "/api")
    # Server-side direct calls are not browser fetches.
    return {p for p in paths if "${" not in p and "*" not in p}


def _rewrite_sources():
    text = (ROOT / "web/next.config.ts").read_text()
    return re.findall(r'source:\s*"(/api/[^"]*)"', text)


def _covered(path, sources):
    parts = path.split("/")
    for source in sources:
        sparts = source.split("/")
        if len(sparts) != len(parts):
            continue
        if all(s == p or s.startswith(":") or p == ":param"
               for s, p in zip(sparts, parts)):
            return True
    return False


def test_every_api_ts_path_has_a_rewrite():
    sources = _rewrite_sources()
    missing = sorted(
        p for p in _api_paths() if not _covered(p, sources))
    assert missing == [], (
        f"/api paths fetched in web/lib/api.ts with no rewrite "
        f"in web/next.config.ts: {missing}")

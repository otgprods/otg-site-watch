#!/usr/bin/env python3
"""Builds the backup copy of this website for GitHub Pages (used only if Cloudflare goes down).

Run once a day by .github/workflows/backup-mirror.yml in otgprods/otg-site-watch. Nothing here changes the live Cloudflare site.

    python3 .github/backup/build_backup.py SOURCE_DIR [--exclude PATTERN ...] [--noindex PREFIX ...]

- Copies the files Cloudflare would publish from SOURCE_DIR into _backup_site/.
  Anything listed in SOURCE_DIR/.assetsignore (same rules Cloudflare uses) and every --exclude pattern is left out,
  so private files (tools, wrangler.toml, worker.js, logs, client rooms) never reach the backup.
- GitHub Pages ignores Cloudflare's _redirects file, so each simple redirect whose old address has no page of its own
  becomes a tiny HTML page that forwards to the new address (old links and Google results keep working).
- HTML pages under each --noindex prefix get <meta name="robots" content="noindex, nofollow"> if they lack one,
  standing in for the X-Robots-Tag header the Cloudflare Worker adds (GitHub Pages cannot set headers).
"""
import argparse, fnmatch, html, os, pathlib, shutil, subprocess, sys

OUT = pathlib.Path("_backup_site")
ALWAYS_SKIP = [".git", ".github", ".wrangler", ".DS_Store", ".assetsignore", ".gitignore", ".gitattributes",
               "wrangler.toml", "wrangler.jsonc", "wrangler.json", "_headers", "_redirects", "node_modules",
               "_backup_site", "EDIT-LOG*.txt"]


def load_patterns(src, extra):
    pats = list(ALWAYS_SKIP) + list(extra)
    ign = src / ".assetsignore"
    if ign.exists():
        for line in ign.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                pats.append(line)
    return pats


def skipped(rel, pats):
    """gitignore-style match: a pattern without a slash matches any path segment; with a slash, the path from root."""
    parts = rel.split("/")
    for p in pats:
        neg = p.startswith("!")
        if neg:
            continue  # negations are not used in these repos; never un-skip anything (safer)
        p = p.rstrip("/")
        anchored = "/" in p.lstrip("/")
        p = p.lstrip("/")
        if anchored:
            if fnmatch.fnmatch(rel, p) or rel.startswith(p + "/") or any(
                    fnmatch.fnmatch("/".join(parts[:i]), p) for i in range(1, len(parts) + 1)):
                return True
        else:
            if any(fnmatch.fnmatch(seg, p) for seg in parts):
                return True
    return False


def tracked_files(src, walk=False):
    """Only files committed to git (never stray local files), or with walk=True every file in a build folder."""
    if walk:
        return [p.relative_to(src).as_posix() for p in src.rglob("*") if p.is_file()]
    out = subprocess.run(["git", "ls-files", "-z", "--", "."], cwd=src, capture_output=True, check=True).stdout
    return [f for f in out.decode().split("\0") if f]


def page_exists(path):
    p = path.strip("/")
    if p == "":
        return (OUT / "index.html").exists()
    return any((OUT / c).exists() for c in (p, p + ".html", p + "/index.html"))


def redirect_stubs(src, pats=()):
    rfile = src / "_redirects"
    if not rfile.exists():
        return 0
    made = 0
    for line in rfile.read_text().splitlines():
        bits = line.split("#", 1)[0].split()
        if len(bits) < 2:
            continue
        old, new = bits[0], bits[1]
        if not old.startswith("/") or any(c in old for c in "*:") or "." in old.rsplit("/", 1)[-1] and not old.endswith(".html"):
            continue
        if page_exists(old) or old.strip("/") == "" or skipped(old.strip("/"), pats):
            continue
        target = OUT / (old.strip("/").removesuffix(".html") + ".html")
        if target.exists():
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        n = html.escape(new, quote=True)
        target.write_text(
            f'<!doctype html><meta charset="utf-8"><title>Moved</title><link rel="canonical" href="{n}">'
            f'<meta http-equiv="refresh" content="0; url={n}"><meta name="robots" content="noindex">'
            f'<p>This page has moved to <a href="{n}">{html.escape(new)}</a>.</p>\n')
        made += 1
    return made


def add_noindex(prefixes):
    n = 0
    for pre in prefixes:
        base = OUT / pre.strip("/")
        if not base.exists():
            continue
        for f in base.rglob("*.html"):
            t = f.read_text(errors="ignore")
            low = t.lower()
            if 'name="robots"' in low or "name='robots'" in low:
                continue
            tag = '<meta name="robots" content="noindex, nofollow">'
            i = low.find("<head>")
            t = t[:i + 6] + tag + t[i + 6:] if i >= 0 else tag + t
            f.write_text(t)
            n += 1
    return n


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("source")
    ap.add_argument("--exclude", action="append", default=[])
    ap.add_argument("--noindex", action="append", default=[])
    ap.add_argument("--built", action="store_true", help="SOURCE is a generated build folder: take every file in it")
    a = ap.parse_args()
    src = pathlib.Path(a.source).resolve()
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir()
    pats = load_patterns(src, a.exclude)
    copied, size = 0, 0
    for rel in tracked_files(src, a.built):
        if skipped(rel, pats):
            continue
        s = src / rel
        if not s.is_file():
            continue
        d = OUT / rel
        d.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(s, d)
        copied += 1
        size += s.stat().st_size
    if not (OUT / "index.html").exists():
        sys.exit("No index.html in the backup copy, stopping.")
    stubs = redirect_stubs(src, pats)
    noidx = add_noindex(a.noindex)
    (OUT / ".nojekyll").write_text("")
    print(f"Backup copy: {copied} files, {size / 1e6:.1f} MB, {stubs} redirect pages, {noidx} pages marked noindex")
    if size > 950e6:
        sys.exit("Backup copy is over GitHub Pages' 1 GB limit.")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Route lists from `route:list --json` in Laravel PHP, Laravel for Go or Laravel for Rust.

  python3 -I routes.py table <routes.json|->      Markdown table
  python3 -I routes.py diff <source.json> <port.json> [--ignore REGEX ...]
      --ignore drops URIs matching REGEX on both sides (package or framework routes
      such as '^/(_ignition|sanctum|up$|_workflow)'). It sees the URI as this diff prints it,
      without the domain.
      Compares (methods, domain, uri), then each pair's middleware by short name
      (last path segment, case and underscores ignored, so `go.laravel.com/middleware.StartSession`
      and `laravel::session::start_session` both compare as `startsession`). Middleware names
      differ between frameworks; read the diff, don't expect zero.
      Exit 1 when routes are missing on either side, or when there are none to compare.

Go and Rust emit [{"methods": [...], "uri", "name", "handler", "middleware": [...]}].
PHP emits [{"method": "GET|HEAD", "uri" (no leading slash), "name", "action", "middleware"}],
often after deprecation noise on stdout; anything before the first `[` is skipped.
URIs are compared with a leading slash. PHP middleware like `Authenticate:api` compares as `Authenticate`.
Catch-alls are shown as `{*name}` and fallback routes as `{fallback}`.
The JSON can't tell these apart, so check them by hand:
  - PHP lists a catch-all as plain `{name}`, so against PHP it equals an ordinary parameter.
  - Go lists its fallback as `GET {fallback...}`, the same as a GET catch-all you named `fallback`;
    Rust lists its fallback as `GET {fallback}`, the same as a GET parameter you named `fallback`.
PHP's `Route::any` (every verb, with or without QUERY) equals `ANY`, and its
`{fallbackPlaceholder}` equals `{fallback}`. Go's `Any` also answers QUERY, Rust v0.7.0's `any`
doesn't: a NOTE line lists those routes, without changing the exit code.
Port it as Go's `Any` or Rust's `any`: a Go `Match` listing the same verbs is MISSING and EXTRA.
Go lists `/up`; Rust doesn't. Rust always lists `/_workflow/resume`. PHP lists package routes.
"""
import json
import re
import sys
from collections import defaultdict

PHP_VERBS = {"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"}  # newer releases add QUERY
php = False  # set by diff when either side is a PHP list


def load(path):
    raw = sys.stdin.read() if path == "-" else open(path).read()
    data = json.loads(raw[raw.index("["):] if "[" in raw else raw)
    return data if isinstance(data, list) else data.get("routes", [])


def methods(r):
    m = r.get("methods") or r.get("method") or []
    m = m if isinstance(m, list) else str(m).split("|")
    if not m:
        return "ANY"  # Go lists catch-all routes with an empty method list
    if php and "method" in r and set(m) - {"QUERY"} == PHP_VERBS:
        return "ANY"
    return "|".join(x for x in m if x != "HEAD") or "HEAD"


def short(name):
    name = re.sub(r"\[.*\]$|<.*>$", "", str(name))  # Go and Rust type parameters
    if "\\" in name:  # PHP class name, maybe with ":params"
        name = name.split(":", 1)[0]
    return re.split(r"[./:\\]+", name)[-1]


def uri(r):
    # Go writes catch-alls as {name...} and its fallback as {fallback...}; Rust {*name} and {fallback}.
    path = "/" + str(r.get("uri", "")).lstrip("/")
    if methods(r) == "GET":  # both frameworks' own fallback is GET and HEAD only
        path = path.replace("{fallback...}", "{fallback}")
    path = re.sub(r"\{(\w+)\.\.\.\}", r"{*\1}", path)
    if php:
        path = path.replace("{*", "{").replace("{fallbackPlaceholder}", "{fallback}")
    return path


def key(r):
    return (methods(r), r.get("domain") or "", uri(r))


def group(rows):
    groups = defaultdict(list)
    for r in rows:
        groups[key(r)].append(r)
    return groups


if len(sys.argv) < 3 or sys.argv[1] not in ("table", "diff"):
    sys.exit(__doc__)

if sys.argv[1] == "table":
    rows = load(sys.argv[2])
    print("| Method | URI | Name | Handler | Middleware |\n|---|---|---|---|---|")
    for r in rows:
        mw = ", ".join(short(m) for m in r.get("middleware") or [])
        print(f"| {methods(r)} | {r.get('domain') or ''}{uri(r)} | {r.get('name') or ''} | {r.get('handler') or r.get('action') or ''} | {mw} |")
    print(f"\nTotal: {len(rows)}")
    sys.exit(0)

if len(sys.argv) < 4:
    sys.exit(__doc__)
ignore = []
i = 4
while i < len(sys.argv):
    if sys.argv[i] == "--ignore" and i + 1 < len(sys.argv):
        ignore.append(re.compile(sys.argv[i + 1]))
        i += 2
    else:
        sys.exit(f"unknown argument or missing value: {sys.argv[i]}\n{__doc__}")


def keep(r):
    return not any(p.search(uri(r)) for p in ignore)


src_rows, dst_rows = load(sys.argv[2]), load(sys.argv[3])
php = any("method" in r for r in src_rows + dst_rows)
src_rows, dst_rows = [r for r in src_rows if keep(r)], [r for r in dst_rows if keep(r)]
if not src_rows and not dst_rows:
    sys.exit("nothing to compare: no routes on either side")
src, dst = group(src_rows), group(dst_rows)
# A route listed twice on one side needs two on the other.
missing = [k for k in sorted(src) for _ in src[k][len(dst.get(k, [])):]]
extra = [k for k in sorted(dst) for _ in dst[k][len(src.get(k, [])):]]
for k in missing:
    print(f"MISSING in port: {k[0]} {k[1]}{k[2]}")
for k in extra:
    print(f"EXTRA in port:   {k[0]} {k[1]}{k[2]}")
for k in sorted(set(src) & set(dst)):
    for source, port in zip(src[k], dst[k]):
        a = sorted(short(m) for m in source.get("middleware") or [])
        b = sorted(short(m) for m in port.get("middleware") or [])
        # ResolveUser (Go/PHP) and resolve_user (Rust) are the same name.
        if sorted(x.replace("_", "").lower() for x in a) != sorted(x.replace("_", "").lower() for x in b):
            print(f"MIDDLEWARE {k[0]} {k[1]}{k[2]}: source {a} port {b}")
        if (source.get("name") or "") != (port.get("name") or ""):
            print(f"NAME {k[0]} {k[1]}{k[2]}: source {source.get('name') or '-'} port {port.get('name') or '-'}")
        if "QUERY" in str(source.get("method")) and port.get("methods") == ["ANY"]:
            print(f"NOTE {k[0]} {k[1]}{k[2]}: PHP also answers QUERY here, Rust's `any` may not")
print(f"{len(src_rows)} source routes, {len(dst_rows)} port routes, {len(missing)} missing, {len(extra)} extra")
sys.exit(1 if missing or extra else 0)

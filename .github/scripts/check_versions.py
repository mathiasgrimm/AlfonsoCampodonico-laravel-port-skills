"""Say when the skills are behind: compare versions.json with the newest releases, and
look up what the skills cite in the newest source.

    python3 .github/scripts/check_versions.py            print what it finds
    python3 .github/scripts/check_versions.py --issue    also keep the repo's issue current

Exit code 0: up to date. 1: behind. 2: couldn't tell, because a server was down or its
answer made no sense; the issue is left alone.

Downloads are read in memory and never written, unpacked or run. Of their content, only
version numbers reach the issue.
"""
import fnmatch
import functools
import io
import json
import re
import subprocess
import sys
import tarfile
import urllib.request
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TITLE = "The skills are behind the newest Laravel releases"
UP_TO_DATE = "The skills are up to date."
INTRO = ("Found by `.github/scripts/check_versions.py`, which closes this issue once the skills and "
         "`versions.json` are updated.\n\n")

# Name and release notes. The two frameworks have no GitHub releases, only a changelog.
PRODUCTS = {
    "laravel": ("Laravel PHP", "https://github.com/laravel/framework/releases/tag/v{}"),
    "rust": ("Laravel for Rust", "https://github.com/laravel/rust-framework/blob/v{}/CHANGELOG.md"),
    "go": ("Laravel for Go", "https://github.com/laravel/go-framework/blob/v{}/CHANGELOG.md"),
    "rust app": ("Laravel for Rust app skeleton", "https://github.com/laravel/rust/releases/tag/v{}"),
    "go app": ("Laravel for Go app skeleton", "https://github.com/laravel/go/releases/tag/v{}"),
}

# Features the skills call missing: what the Go or Rust docs would have to call them, and
# the section of the PHP skills' concept maps to update. Only exact API names: the docs
# also mention missing features in prose. Remove an entry once the skills cover it.
GAPS = {
    r"with_?trashed": "Soft deletes",
    r"global_?scope": "Scopes (local / global)",
    r"migrate:rollback": "Migrations",
    r"until_?processing": "Queues: defining & dispatching jobs",
    r"unread_?notifications": "Notifications",
    r"MAIL_HOST": "Mail",
    r"argon2id": "Hashing",
}

# `rust:crate/laravel-rust/src/serve.rs` `run` (the loop), `Server`; go:docs/urls.md #signed-urls
CITATION = re.compile(r'(go|rust):(docs|src|app|crate/[\w-]+)/([\w./*-]*)(?![\w<{])`?'
                      r'((?:(?:\):| \([^()\n]*\),)?,? ?(?:`\w+(?:\(\))?`|#[\w-]+))*)')
# (docs: session.md, cache.md#locks; source session/*.go; skeleton package.json)
POINTER = re.compile(r"\(docs: ([^)]*)\)")


class Unusable(Exception):
    """A server is down or its answer makes no sense, which says nothing about the skills."""


@contextmanager
def reading(what):
    try:
        yield
    except Exception as error:
        raise Unusable(f"no usable answer from {what}: {error!r}") from error


def fetch(url):
    request = urllib.request.Request(url, headers={"User-Agent": "version-check"})
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.read()


def dotted(version):
    return ".".join(map(str, version))


def crate_index(name):
    return f"https://index.crates.io/{name[:2]}/{name[2:4]}/{name}"


def from_packagist(answer):
    return [release["version"] for release in json.loads(answer)["packages"]["laravel/framework"]]


def from_crates(answer):
    releases = map(json.loads, answer.splitlines())
    return [release["vers"] for release in releases if not release["yanked"]]


def from_git_tags(answer):
    return re.findall(r"refs/tags/(\S+)", answer.decode())


REGISTRIES = {
    "laravel": ("https://repo.packagist.org/p2/laravel/framework.json", from_packagist),
    "rust": (crate_index("laravel-rust"), from_crates),
    "go": ("https://github.com/laravel/go-framework.git/info/refs?service=git-upload-pack", from_git_tags),
    "rust app": ("https://github.com/laravel/rust.git/info/refs?service=git-upload-pack", from_git_tags),
    "go app": ("https://github.com/laravel/go.git/info/refs?service=git-upload-pack", from_git_tags),
}


@functools.cache
def releases(package):
    """Every release of a product or crate, newest last. Pre-releases don't have the plain x.y.z form."""
    url, parse = REGISTRIES.get(package) or (crate_index(package), from_crates)
    with reading(url):
        plain = (re.fullmatch(r"v?([0-9]{1,6})\.([0-9]{1,6})\.([0-9]{1,6})", v) for v in parse(fetch(url)))
        found = sorted({tuple(map(int, match.groups())) for match in plain if match})
        if not found:
            raise ValueError("it names no release")
        return found


@functools.cache
def source(package):
    """{path: text} of a package's newest release. Empty for a crate that the newest Laravel for Rust dropped."""
    newest = releases("rust" if package.startswith("laravel-rust") else package)[-1]
    if package.startswith("laravel-rust-") and newest not in releases(package):
        return {}
    version = dotted(newest)
    repo = {"go": "go-framework", "go app": "go", "rust app": "rust"}.get(package)
    url = (f"https://codeload.github.com/laravel/{repo}/tar.gz/refs/tags/v{version}" if repo
           else f"https://static.crates.io/crates/{package}/{package}-{version}.crate")
    with reading(url), tarfile.open(fileobj=io.BytesIO(fetch(url)), mode="r:gz") as archive:
        files = {member.name.partition("/")[2]: archive.extractfile(member).read().decode(errors="replace")
                 for member in archive if member.isfile()}
        if not files:
            raise ValueError("it has no files")
        return files


def checked_versions(versions):
    """The oldest version that a skill was checked against, per product."""
    checked = {}
    for skill, pair in versions.items():
        names = re.fullmatch(r"port-(\w+)-to-(\w+)", skill).groups()
        for name, version in zip(names, (pair["from"], pair["to"])):
            version = tuple(map(int, version.split(".")))
            checked[name] = min(version, checked.get(name, version))
    return checked | {"rust app": checked["rust"], "go app": checked["go"]}


def newer_releases(checked):
    """{"Major": [line per product], ..}"""
    found = {"Major": [], "Minor": [], "Patch": []}
    for product, (name, notes) in PRODUCTS.items():
        ours, known = checked[product], releases(product)
        if known[-1] < ours and not product.endswith(" app"):  # a skeleton can lag behind its framework
            raise Unusable(f"the newest {name} is said to be {dotted(known[-1])}, but we checked {dotted(ours)}")
        for level, same in (("Major", 0), ("Minor", 1), ("Patch", 2)):
            links = [f"[{dotted(v)}]({notes.format(dotted(v))})" for v in known
                     if v > ours and v[:same] == ours[:same] and v[same] != ours[same]]
            if links:
                found[level].append(f"- {name}, checked against {dotted(ours)}: {', '.join(links)}")
    return found


def citations(skill, text):
    """(language, root, path, names) for everything the text points at."""
    if skill.startswith("port-laravel-to-"):
        language = skill.removeprefix("port-laravel-to-")
        for pointer in POINTER.findall(text):
            for part in pointer.split(";"):
                root = {"source": "src", "skeleton": "app"}.get(part.split()[0], "docs")
                files = re.findall(r"[\w*./-]+\.(?:md|go|rs|ts|json|html)\b(?:#[\w-]+)?", part)
                text += "".join(f"\n{language}:{root}/{file}" for file in files)
    for language, root, path, names in CITATION.findall(text):
        yield language, root, path.rstrip("."), re.findall(r"#?[\w-]+", re.sub(r" \([^()]*\)", "", names))


def lookup(language, root, path):
    """The text of the cited files, or None when there are none."""
    if root == "app":
        files = source(f"{language} app")
    elif language == "go":
        files = source("go")
    else:
        files = source("laravel-rust" if root == "docs" else root.removeprefix("crate/"))
    if root == "docs":
        path = f"docs/{path}"
    if path.endswith("/") or not path:
        path += "*"
    texts = [files[name] for name in files if fnmatch.fnmatchcase(name, path)]
    return "\n".join(texts) if texts else None


def broken_citations(skills):
    """One line per cited file that is gone and per name that is no longer in its file."""
    cited = {}
    for file in sorted(skills.glob("*/**/*.md")):
        skill = file.relative_to(skills).parts[0]
        for language, root, path, names in citations(skill, file.read_text()):
            for name in names or [""]:
                cited.setdefault((language, root, path, name), set()).add(skill)
    lines = []
    for (language, root, path, name), where in cited.items():
        text = lookup(language, root, path)
        found = text is not None and (not name or (
            f'name="{name[1:]}"' in text if name.startswith("#") else re.search(rf"\b{name}\b", text)))
        if not found:
            what = f"`{name}` in " if name and text is not None else ""
            lines.append(f"- {what}`{language}:{root}/{path}` ({', '.join(sorted(where))})")
    return list(dict.fromkeys(lines))  # a file that is gone is reported once, not per name


def arrived_features():
    lines = []
    for language in ("go", "rust"):
        docs = lookup(language, "docs", "") or ""
        for pattern, section in GAPS.items():
            if re.search(pattern, docs, re.I):
                lines.append(f"- `{pattern}`: see \"{section}\" in `port-laravel-to-{language}`")
    return lines


def report(root):
    """The text of the issue, or None when all is well."""
    sections = newer_releases(checked_versions(json.loads((root / "versions.json").read_text())))
    sections["Cited by a skill, but gone from the newest release"] = broken_citations(root / "skills")
    sections["Called missing by a skill, but now mentioned in the docs"] = arrived_features()
    text = ""
    for title, lines in sections.items():
        if lines:
            shown = lines[:100]  # GitHub refuses an issue over 65,536 characters
            if len(lines) > 100:
                shown.append(f"- and {len(lines) - 100} more")
            text += f"## {title}\n\n" + "\n".join(shown) + "\n\n"
    return INTRO + text.strip() if text else None


def github(path, method="GET", **fields):
    """Call the API of the repo that gh is set to."""
    run = subprocess.run(["gh", "api", f"repos/{{owner}}/{{repo}}{path}", "--method", method, "--input", "-"],
                         input=json.dumps(fields), stdout=subprocess.PIPE, text=True, check=True)
    return json.loads(run.stdout)


def update_issue(text):
    """Keep one issue: open while the skills are behind, and touched only when its text changes."""
    if not github("")["has_issues"]:
        print("Issues are turned off in this repo, so there is none to update.")
        return
    ours = github("/issues?creator=github-actions[bot]&state=all&per_page=100")
    issue = next((issue for issue in ours if issue["title"] == TITLE), None)
    body = text or UP_TO_DATE
    if issue is None:
        if text:
            github("/issues", "POST", title=TITLE, body=body)
    elif (issue["body"] or "").split() != body.split():
        github(f"/issues/{issue['number']}", "PATCH", body=body, state="open" if text else "closed")


def main():
    try:
        text = report(ROOT)
        print(text or UP_TO_DATE)
        if "--issue" in sys.argv[1:]:
            with reading("GitHub's issues"):
                update_issue(text)
    except Unusable as error:
        print(f"Couldn't check: {error}")
        return 2
    return 1 if text else 0


if __name__ == "__main__":
    sys.exit(main())

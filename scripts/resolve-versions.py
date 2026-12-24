#!/usr/bin/env python3
"""
Resolve the exact MongoDB Community + mongosh artifacts mongodb-slim should build.

By default it tracks the newest supported LTS major lines automatically: it keeps
the newest N major numbers (N defaults to 2), and a brand-new major is only
adopted once its x.0.0 GA release is at least 21 days old. That gives a rolling
window: 9.0 + 8.0 became the pair about three weeks after 9.0 shipped, and 7.0
dropped out of the builds at that point. You can pin the tracked
set with --tracked-majors "8.0 7.0", or build only part of it with --majors "8.0".
The 'latest' tag always belongs to the newest tracked major.

For each tracked major it finds the latest production, non-release-candidate
version, picks a glibc + OpenSSL-3 "targeted" tarball that exists for BOTH
x86_64 and aarch64, and records the official sha256 for each arch. It also
resolves the latest mongosh (the OpenSSL-3 Linux build) and its checksums.

Output is a single JSON document on stdout (see --images-only for just the list).

Usage:
    resolve-versions.py [--majors "8.0"] [--tracked-majors "8.0 7.0"] [--keep-majors 2]
                        [--new-major-min-age-days 21] [--full-json PATH]
                        [--images-only] [--today YYYY-MM-DD]
"""
import argparse
import datetime
import json
import os
import re
import sys
import urllib.request

FULL_JSON_URL = "https://downloads.mongodb.org/full.json"
MONGOSH_API = "https://api.github.com/repos/mongodb-js/mongosh/releases/latest"

# All of these ship glibc binaries linked against OpenSSL 3, which matches
# Wolfi. First target (in order) that has both x86_64 and aarch64 wins.
TARGET_PRIORITY = ["ubuntu2404", "ubuntu2204", "rhel93", "rhel90", "debian12"]


def _get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "mongodb-slim-resolver"})
    token = os.environ.get("GITHUB_TOKEN")
    if token and "api.github.com" in url:
        req.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(req, timeout=120) as r:
        return r.read()


def load_full_json(path):
    data = open(path, "rb").read() if path else _get(FULL_JSON_URL)
    return json.loads(data)


def ver_tuple(v):
    return tuple(int(x) for x in v.split("."))


def parse_feed_date(s):
    # MongoDB's feed uses MM/DD/YYYY
    return datetime.datetime.strptime(s, "%m/%d/%Y").date()


def candidates_for_major(feed, major):
    """major like '8.0' -> its production, non-rc versions, newest first.

    MongoDB sometimes lists a release in the feed before its binaries are
    published, with an empty downloads array. Returning every candidate lets
    the caller fall back to the newest one that actually has artifacts.
    """
    prefix = major + "."
    cands = [
        e["version"]
        for e in feed["versions"]
        if e.get("production_release") and not e.get("release_candidate")
        and e["version"].startswith(prefix)
    ]
    return sorted(set(cands), key=ver_tuple, reverse=True)


def major_ga_date(feed, major_int):
    """GA date of {major}.0.0, else the earliest GA date in the {major}.0.x line."""
    dot0 = f"{major_int}.0.0"
    dates = []
    for e in feed["versions"]:
        v = e["version"]
        if not e.get("production_release") or e.get("release_candidate") or not e.get("date"):
            continue
        if not v.startswith(f"{major_int}.0."):
            continue
        try:
            d = parse_feed_date(e["date"])
        except ValueError:
            continue
        if v == dot0:
            return d
        dates.append(d)
    return min(dates) if dates else None


def auto_tracked_majors(feed, keep, min_age_days, today):
    """The newest `keep` LTS major lines, holding back a too-new newest major."""
    majors = set()
    for e in feed["versions"]:
        v = e["version"]
        if e.get("production_release") and not e.get("release_candidate") and re.match(r"^\d+\.0\.\d+$", v):
            majors.add(int(v.split(".")[0]))
    desc = sorted(majors, reverse=True)
    if not desc:
        return []
    newest = desc[0]
    ga = major_ga_date(feed, newest)
    if ga is not None and (today - ga).days < min_age_days:
        # Not adopted yet; keep tracking the previous lines until it matures.
        desc = desc[1:]
    return [f"{m}.0" for m in desc[:keep]]


def archives_for_version(feed, version):
    entry = next((e for e in feed["versions"] if e["version"] == version), None)
    if not entry:
        return {}
    # target -> {arch -> sha256} for community ("targeted") builds
    out = {}
    for d in entry.get("downloads", []):
        if d.get("edition") != "targeted":
            continue
        arch = d.get("arch")
        if arch not in ("x86_64", "aarch64"):
            continue
        sha = d.get("archive", {}).get("sha256")
        if not sha:
            continue
        out.setdefault(d.get("target"), {})[arch] = sha
    return out


def pick_target(archives):
    for t in TARGET_PRIORITY:
        a = archives.get(t, {})
        if "x86_64" in a and "aarch64" in a:
            return t, a["x86_64"], a["aarch64"]
    return None, None, None


def resolve_mongosh():
    rel = json.loads(_get(MONGOSH_API))
    version = rel["tag_name"].lstrip("v")
    shas = {}
    for asset in rel.get("assets", []):
        name = asset["name"]
        digest = (asset.get("digest") or "").removeprefix("sha256:")
        if name == f"mongosh-{version}-linux-x64-openssl3.tgz":
            shas["amd64"] = digest
        elif name == f"mongosh-{version}-linux-arm64-openssl3.tgz":
            shas["arm64"] = digest
    if "amd64" not in shas or "arm64" not in shas:
        raise SystemExit(f"could not resolve mongosh {version} openssl3 checksums")
    return version, shas["amd64"], shas["arm64"]


def compute_tags(images, latest_major):
    """Assign version, X.Y and X tags, plus 'latest' to the latest_major image.

    latest_major is passed in, not taken from images, because a manual run can
    build just an older major, and that must not move 'latest' backwards.
    """
    # highest version per leading component (holds the "8"/"7"/"9" tag)
    top_by_first = {}
    for i in images:
        first = i["version"].split(".")[0]
        vt = ver_tuple(i["version"])
        if first not in top_by_first or vt > top_by_first[first]:
            top_by_first[first] = vt
    for i in images:
        vt = ver_tuple(i["version"])
        first = i["version"].split(".")[0]
        tags = [i["version"], i["major"]]
        if vt == top_by_first[first]:
            tags.append(first)
        if i["major"] == latest_major:
            tags.append("latest")
        i["tags"] = list(dict.fromkeys(tags))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--majors", default="",
                    help="build only these space-separated majors; blank means all tracked ones")
    ap.add_argument("--tracked-majors", default=os.environ.get("TRACKED_MAJORS", ""),
                    help="pin the tracked majors; blank means auto-select")
    ap.add_argument("--keep-majors", type=int, default=int(os.environ.get("KEEP_MAJORS", "2")))
    ap.add_argument("--new-major-min-age-days", type=int,
                    default=int(os.environ.get("NEW_MAJOR_MIN_AGE_DAYS", "21")))
    ap.add_argument("--full-json", default=None, help="local full.json (else download)")
    ap.add_argument("--images-only", action="store_true", help="print only the images array")
    ap.add_argument("--today", default=None, help="override today (YYYY-MM-DD), for testing")
    args = ap.parse_args()

    feed = load_full_json(args.full_json)

    today = datetime.date.fromisoformat(args.today) if args.today else datetime.date.today()
    tracked = args.tracked_majors.split() or auto_tracked_majors(
        feed, args.keep_majors, args.new_major_min_age_days, today)
    if not tracked:
        raise SystemExit("could not determine tracked majors automatically")
    majors = args.majors.split() or tracked
    print(f"tracked majors: {' '.join(tracked)}; building: {' '.join(majors)}", file=sys.stderr)

    msh_ver, msh_amd64, msh_arm64 = resolve_mongosh()

    images = []
    for major in majors:
        cands = candidates_for_major(feed, major)
        if not cands:
            print(f"warning: no production release found for major {major}", file=sys.stderr)
            continue
        # Walk newest to oldest and take the first release that actually has
        # dual-arch OpenSSL-3 tarballs. A release whose binaries are not out yet
        # is skipped rather than failing the whole run.
        version = target = sha_amd64 = sha_arm64 = None
        for cand in cands:
            target, sha_amd64, sha_arm64 = pick_target(archives_for_version(feed, cand))
            if target:
                version = cand
                break
            print(f"note: skipping {cand}, no dual-arch OpenSSL-3 tarballs published yet",
                  file=sys.stderr)
        if not version:
            print(f"warning: no usable release found for major {major}", file=sys.stderr)
            continue
        images.append({
            "version": version,
            "major": major,
            "target": target,
            "sha256_amd64": sha_amd64,
            "sha256_arm64": sha_arm64,
            "mongosh_version": msh_ver,
            "mongosh_sha256_amd64": msh_amd64,
            "mongosh_sha256_arm64": msh_arm64,
        })

    if not images:
        raise SystemExit("resolved no images")

    compute_tags(images, latest_major=max(tracked, key=ver_tuple))

    if args.images_only:
        print(json.dumps(images))
    else:
        print(json.dumps({
            "mongosh_version": msh_ver,
            "mongosh_sha256_amd64": msh_amd64,
            "mongosh_sha256_arm64": msh_arm64,
            "images": images,
        }, indent=2))


if __name__ == "__main__":
    main()

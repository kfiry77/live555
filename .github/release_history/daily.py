import re
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

from .importer import IDENTITY, IMPORT_REF, TRAILER, _commit, tag_ref, tree_entries
from .inventory import InventoryError, git
from .snapshot import BUILD_TOOLS, SYNC_PACKAGE, fingerprint
from .upstream import latest_snapshot

RELEASE_TAG = re.compile(r"refs/tags/live\.([0-9]{4}\.[0-9]{2}\.[0-9]{2})")
GIT_TIMEOUT = 120
WORKFLOW = b".github/workflows/live555-sync-upstream.yml"
TRUSTED_FILES = {
    WORKFLOW,
    b".github/workflows/live555-build-current.yml",
    b".github/workflows/live555-build-raspberry-pi.yml",
} | {path.encode("ascii") for path in BUILD_TOOLS}
MODULE = re.compile(re.escape(SYNC_PACKAGE.encode("ascii")) + rb"/[a-z_]+\.py")


def stage_import(repository, entry, files):
    tip = git(repository, "rev-parse", "--verify", "HEAD").decode("ascii").strip()
    releases = {}
    refs = git(repository, "for-each-ref", "--format=%(refname) %(objecttype) %(objectname)",
               "refs/tags/live.*")
    for line in refs.splitlines():
        ref, kind, oid = line.split(b" ")
        if not (match := RELEASE_TAG.fullmatch(ref.decode("ascii", errors="surrogateescape"))):
            continue
        release = match[1]
        try:
            date.fromisoformat(release.replace(".", "-"))
        except ValueError as exc:
            raise InventoryError(f"invalid existing release tag date: live.{release}") from exc
        if kind != b"commit":
            raise InventoryError(f"live.{release} is not a lightweight commit tag")
        releases[release] = oid.decode("ascii")

    if not releases:
        raise InventoryError("import has no release tags")
    latest = max(releases)
    parent = releases[latest]
    if git(repository, "merge-base", tip, parent).decode("ascii").strip() != parent:
        raise InventoryError(f"import checkout does not contain newest release tag live.{latest}")
    source = tree_entries(repository, parent)
    checkout = tree_entries(repository, tip)
    overlay = checkout.keys() - source.keys()
    if (WORKFLOW not in overlay or any(checkout.get(path) != value for path, value in source.items())
            or any((path not in TRUSTED_FILES and not MODULE.fullmatch(path)) or checkout[path][0] != "100644"
                   for path in overlay)):
        raise InventoryError("import checkout must match the newest release plus trusted sync files")

    release = entry["date"]
    if release in releases:
        if tree_entries(repository, releases[release]) != fingerprint(files):
            raise InventoryError(f"official snapshot conflicts with existing tag live.{release}")
        return None
    if release < latest:
        raise InventoryError(f"missing release live.{release} predates the import tip live.{latest}; cannot append")

    release_commit = _commit(repository, entry, files, parent, {oid for _, oid in source.values()})

    # Keep the tag on the source-only history and carry the trusted tooling on import.
    tree = git(repository, "merge-tree", "--write-tree", tip, release_commit).decode("ascii").strip()
    expected = fingerprint(files) | {path: checkout[path] for path in overlay}
    if tree_entries(repository, tree) != expected:
        raise InventoryError(f"{release}: import tree does not match the release plus trusted sync files")
    branch_commit = git(
        repository, "-c", f"user.name={IDENTITY.split(' <')[0]}",
        "-c", "user.email=archive@example.invalid", "commit-tree", tree,
        "-p", tip, "-p", release_commit, "--no-gpg-sign", "-F", "-",
        input=f"Sync LIVE555 {release}\n\n{TRAILER}\n".encode("ascii"),
    ).decode("ascii").strip()
    return branch_commit, release_commit


def push_import(repository, entry, branch_commit, release_commit):
    git(repository, "push", "--atomic", "--no-follow-tags", "--", "origin",
        f"{branch_commit}:{IMPORT_REF}", f"{release_commit}:{tag_ref(entry)}", timeout=GIT_TIMEOUT)


def sync_upstream(repository, report) -> str | None:
    with TemporaryDirectory(prefix="live555-daily-") as directory:
        with latest_snapshot(Path(directory), on_discovered=report) as (entry, files):
            staged = stage_import(repository, entry, files)
        if staged is None:
            report(f"Already imported: live.{entry['date']}")
            return None
        branch_commit, release_commit = staged
        push_import(repository, entry, branch_commit, release_commit)
        report(f"Imported: live.{entry['date']} ({release_commit})")
        return branch_commit

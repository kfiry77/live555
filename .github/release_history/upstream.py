import hashlib
import re
import time
from contextlib import closing, contextmanager
from datetime import date
from html.parser import HTMLParser
from http.client import HTTPException, HTTPSConnection
from io import BytesIO
from urllib.parse import urljoin, urlsplit

from .inventory import InventoryError, cache_archive
from .snapshot import extracted, verify_version

HOST = "download.live555.com"
ORIGIN = f"https://{HOST}/"
CHECKSUM_PATH = "/live555-latest-sha1.txt"
ARCHIVE_PATH = re.compile(r"/live\.([0-9]{4}\.[0-9]{2}\.[0-9]{2})\.tar\.gz")


class _Index(HTMLParser):
    def __init__(self):
        super().__init__()
        self.releases = set()

    def handle_starttag(self, tag, attrs):
        if tag != "a" or not (href := dict(attrs).get("href")):
            return
        parsed = urlsplit(urljoin(ORIGIN, href))
        if not (match := ARCHIVE_PATH.fullmatch(parsed.path)):
            return
        if parsed.scheme != "https" or parsed.netloc != HOST or parsed.query or parsed.fragment:
            raise InventoryError("dated archive link is not a canonical official HTTPS URL")
        release = match[1]
        try:
            date.fromisoformat(release.replace(".", "-"))
        except ValueError as exc:
            raise InventoryError(f"invalid upstream release date: {release}") from exc
        self.releases.add(release)


def latest_date(index):
    parser = _Index()
    try:
        parser.feed(index.decode("utf-8"))
        parser.close()
    except ValueError as exc:
        raise InventoryError(f"invalid official download index: {exc}") from exc
    if not parser.releases:
        raise InventoryError("official download index contains no dated release archives")
    return max(parser.releases)


def _download(path, stream, limit):
    deadline = time.monotonic() + 60
    try:
        with closing(HTTPSConnection(HOST, timeout=15)) as connection:
            connection.request("GET", path)
            with connection.getresponse() as response:
                if response.status != 200:
                    raise InventoryError(f"HTTP {response.status}; redirects are not followed")
                while chunk := response.read1(65536):
                    limit -= len(chunk)
                    if limit < 0 or time.monotonic() > deadline:
                        raise InventoryError("official download exceeded its size or time limit")
                    stream.write(chunk)
    except (HTTPException, OSError, InventoryError) as exc:
        raise InventoryError(f"https://{HOST}{path}: {exc}") from exc


def _read(path, limit):
    stream = BytesIO()
    _download(path, stream, limit)
    return stream.getvalue()


@contextmanager
def latest_snapshot(cache, *, on_discovered=None):
    release = latest_date(_read("/", 1024 * 1024))
    if on_discovered is not None:
        on_discovered(f"Upstream release: live.{release}")
    path = f"/live.{release}.tar.gz"
    checksum = _read(CHECKSUM_PATH, 256).strip().lower()
    if not re.fullmatch(rb"[0-9a-f]{40}", checksum):
        raise InventoryError("invalid published upstream SHA-1 checksum")

    def verified_download(stream):
        _download(path, stream, 64 * 1024 * 1024)
        stream.seek(0)
        actual = hashlib.file_digest(stream, lambda: hashlib.sha1(usedforsecurity=False)).hexdigest()
        if actual.encode("ascii") != checksum:
            raise InventoryError(f"{ORIGIN}{path[1:]}: published checksum does not match archive")

    digest = cache_archive(cache, verified_download)
    entry = {"date": release, "source": {"url": ORIGIN + path[1:]}, "sha256": digest}
    with extracted(cache, entry, daily=True) as files:
        verify_version(files, entry)
        yield entry, files

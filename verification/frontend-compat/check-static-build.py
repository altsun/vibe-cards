"""Verify the loopback server's bounded static snapshot contract (stdlib only)."""
import http.client
import itertools
import os
import shutil
import stat
from http.server import ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from types import SimpleNamespace
from unittest.mock import patch

from static_build import is_linked, request_route, snapshot_build, snapshot_handler


def require_snapshot(files, expected):
    actual = {url: data for url, (_, data) in files.items()}
    if actual != expected:
        raise AssertionError(f"Snapshot does not match expected routes: {sorted(actual)}")


def check_metadata():
    # Independent decision table: symbolic-link bit or an OS reparse marker.
    rows = 0
    for mode, attrs in itertools.product(
            (stat.S_IFDIR, stat.S_IFREG, stat.S_IFLNK),
            (None, 0, stat.FILE_ATTRIBUTE_DIRECTORY, stat.FILE_ATTRIBUTE_REPARSE_POINT,
             stat.FILE_ATTRIBUTE_DIRECTORY | stat.FILE_ATTRIBUTE_REPARSE_POINT)):
        meta = SimpleNamespace(st_mode=mode)
        if attrs is not None:
            meta.st_file_attributes = attrs
        expected = mode == stat.S_IFLNK or attrs in (
            stat.FILE_ATTRIBUTE_REPARSE_POINT,
            stat.FILE_ATTRIBUTE_DIRECTORY | stat.FILE_ATTRIBUTE_REPARSE_POINT,
        )
        assert is_linked(meta) == expected
        rows += 1
    # Stub only lstat for the selected root. It must reject before resolving anything.
    root = Path("simulated-windows-junction")
    junction = SimpleNamespace(st_mode=stat.S_IFDIR,
                               st_file_attributes=stat.FILE_ATTRIBUTE_DIRECTORY
                               | stat.FILE_ATTRIBUTE_REPARSE_POINT)
    with patch.object(Path, "lstat", return_value=junction), patch.object(
            Path, "resolve", side_effect=AssertionError("resolved a redirected root")):
        reject(root, "Windows-style redirected root")
    return rows + 1


def check_routes():
    groups = {
        "/assets/a%2Bb.css": ("a+b.css", "a%2Bb.css", "a%2bb.css", "%61+b.css"),
        "/assets/a%252Bb.css": ("a%252Bb.css", "a%25%32Bb.css"),
        "/assets/caf%C3%A9.css": ("caf%c3%a9.css", "café.css"),
        "/assets/a%20b.css": ("a%20b.css",),
    }
    cases = 0
    for expected, variants in groups.items():
        for name, query in itertools.product(variants, ("", "?smoke=1")):
            assert request_route("/assets/" + name + query) == expected
            cases += 1
    denied = ("https://example.invalid/index.html", "//example.invalid/index.html",
              "/assets/a%XZ.css", "/assets/a%.css", "/assets/a\t.css")
    for target in denied:
        assert request_route(target) is None
        cases += 1
    # A segment may not turn into two path components or be decoded twice.
    assert request_route("/assets%2fa.css") == "/assets%2Fa.css"
    assert request_route("/assets/%252e%252e/x") == "/assets/%252e%252e/x"
    return cases + 2


def check_http(files, expected):
    with ThreadingHTTPServer(("127.0.0.1", 0), snapshot_handler(files)) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=5)
            try:
                cases = {**expected, "/index.html?smoke=1": expected["/index.html"],
                         "/missing.txt": None, "/assets/": None, "/late.txt": None,
                         "/assets/a+b.css": expected["/assets/a%2Bb.css"],
                         "/assets/a%2bb.css?smoke=1": expected["/assets/a%2Bb.css"],
                         "/assets/a%2Fb.css": None, "/assets%2Fa+b.css": None,
                         "/assets/a%XZ.css": None, "/assets/../index.html": None}
                for method, (url, data) in itertools.product(("GET", "HEAD"), cases.items()):
                    conn.request(method, url)
                    result = conn.getresponse()
                    body = result.read()
                    assert result.status == (200 if data is not None else 404), (method, url)
                    if data is not None:
                        assert int(result.getheader("Content-Length")) == len(data)
                        assert body == (data if method == "GET" else b"")
            finally:
                conn.close()
        finally:
            server.shutdown()
            thread.join()


def reject(root, label):
    try:
        snapshot_build(root)
    except ValueError:
        return
    raise AssertionError(f"Accepted {label}")


def main():
    objects = check_routes()
    entries = check_metadata()
    with TemporaryDirectory() as temp:
        parent = Path(temp)
        root = parent / "dist"
        optional = [
            ("assets/app.css", "/assets/app.css", b"body{}"),
            ("assets/card art.svg", "/assets/card%20art.svg", b"<svg/>"),
            ("legal.txt", "/legal.txt", b"fixture"),
        ]
        baseline = {"/index.html": b"<!doctype html>", "/": b"<!doctype html>"}
        for flags in itertools.product((False, True), repeat=len(optional)):
            root.mkdir()
            (root / "index.html").write_bytes(baseline["/"])
            expected = dict(baseline)
            for used, (name, url, data) in zip(flags, optional):
                if used:
                    path = root / name
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(data)
                    expected[url] = data
            files = snapshot_build(root)
            require_snapshot(files, expected)
            shutil.rmtree(root)
        root.mkdir()
        reject(root, "missing index")
        (root / "index.html").write_bytes(baseline["/"])
        plain = root / "plain.txt"
        plain.write_text("synthetic control", encoding="utf-8")
        links = [
            (root / "file-link", plain, False),
            (root / "dir-link", root, True),
            (root / "broken-link", root / "absent", False),
            (parent / "root-link", root, True),
        ]
        for link, target, is_dir in links:
            link.symlink_to(target, target_is_directory=is_dir)
            try:
                reject(link if link.parent == parent else root, "linked build entry")
            finally:
                link.unlink()
        plain.unlink()
        fifo_count = 0
        if hasattr(os, "mkfifo"):
            fifo = root / "pipe"
            os.mkfifo(fifo)
            reject(root, "non-regular entry")
            fifo.unlink()
            fifo_count = 1
        (root / "assets").mkdir()
        (root / "assets" / "a+b.css").write_bytes(b"plus")
        (root / "assets" / "a%2Bb.css").write_bytes(b"literal percent")
        files = snapshot_build(root)
        baseline.update({"/assets/a%2Bb.css": b"plus",
                         "/assets/a%252Bb.css": b"literal percent"})
        (root / "index.html").write_text("changed after snapshot", encoding="utf-8")
        (root / "late.txt").write_text("not in the snapshot", encoding="utf-8")
        check_http(files, baseline)
        print(f"8 build layouts, {5 + fifo_count} rejected inputs, "
              f"{objects} route checks, 28 GET/HEAD and {entries} metadata cases passed.")


if __name__ == "__main__":
    main()

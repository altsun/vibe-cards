"""Verify the loopback server's bounded static snapshot contract (stdlib only)."""
import http.client
import itertools
import os
import shutil
from http.server import ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

from static_build import snapshot_build, snapshot_handler


def require_snapshot(files, expected):
    actual = {url: data for url, (_, data) in files.items()}
    if actual != expected:
        raise AssertionError(f"Snapshot does not match expected routes: {sorted(actual)}")


def check_http(files, expected):
    with ThreadingHTTPServer(("127.0.0.1", 0), snapshot_handler(files)) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=5)
            try:
                cases = {**expected, "/index.html?smoke=1": expected["/index.html"],
                         "/missing.txt": None, "/assets/": None, "/late.txt": None}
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
        files = snapshot_build(root)
        (root / "index.html").write_text("changed after snapshot", encoding="utf-8")
        (root / "late.txt").write_text("not in the snapshot", encoding="utf-8")
        check_http(files, baseline)
        print(f"8 build layouts, {5 + fifo_count} rejected inputs, 12 GET/HEAD cases passed.")


if __name__ == "__main__":
    main()

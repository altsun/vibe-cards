"""Serve a fixed snapshot of a trusted, quiescent build on loopback."""
import mimetypes
import re
import stat
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit


def is_linked(info) -> bool:
    """Classify lstat metadata without following a Windows junction."""
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def snapshot_build(dist: Path) -> dict[str, tuple[str, bytes]]:
    if is_linked(dist.lstat()):
        raise ValueError("Build root must not be a symlink or reparse point")
    root = dist.resolve(strict=True)
    if not root.is_dir():
        raise ValueError("Build root must be a directory")

    files = {}
    pending = [root]
    while pending:
        for entry in pending.pop().iterdir():
            info = entry.lstat()
            kind = info.st_mode
            # Also reject redirects that change the path, e.g. Windows junctions.
            if is_linked(info) or entry.resolve(strict=True) != entry:
                raise ValueError(f"Build contains a linked entry: {entry.name}")
            if stat.S_ISDIR(kind):
                pending.append(entry)
            elif stat.S_ISREG(kind):
                url = quote("/" + entry.relative_to(root).as_posix())
                media_type = mimetypes.guess_type(entry.name)[0] or "application/octet-stream"
                files[url] = (media_type, entry.read_bytes())
            else:
                raise ValueError(f"Build contains a non-regular entry: {entry.name}")
    if "/index.html" not in files:
        raise ValueError("Build output missing; run npm run build first")
    files["/"] = files["/index.html"]
    return files


def request_route(target: str) -> str | None:
    if not target.startswith("/") or target.startswith("//"):
        return None
    if any(ord(char) < 32 or ord(char) == 127 for char in target):
        return None
    url = urlsplit(target)
    if url.scheme or url.netloc or re.search(r"%(?![0-9A-Fa-f]{2})", url.path):
        return None
    # Split before decoding: an encoded separator must never create a new route.
    return "/".join(quote(unquote(segment, errors="strict"), safe="")
                    for segment in url.path.split("/"))


def snapshot_handler(files):
    routes = dict(files)

    class StaticBuildHandler(BaseHTTPRequestHandler):
        def send_asset(self, *, body: bool):
            try:
                route = request_route(self.path)
            except (ValueError, UnicodeError):
                self.send_error(400)
                return
            asset = routes.get(route)
            if asset is None:
                self.send_error(404)
                return
            media_type, data = asset
            self.send_response(200)
            self.send_header("Content-Type", media_type)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            if body:
                self.wfile.write(data)

        def do_GET(self):
            self.send_asset(body=True)

        def do_HEAD(self):
            self.send_asset(body=False)

    return StaticBuildHandler

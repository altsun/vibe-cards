"""Smoke a trusted built app on loopback; not a network sandbox."""
import argparse
import functools
import os
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright


def run(dist: Path, chromium_path: str | None = None, timeout: int = 15_000):
    dist = dist.resolve(strict=True)
    if not (dist / 'index.html').is_file():
        raise RuntimeError('Build output missing; run npm run build first')
    handler = functools.partial(SimpleHTTPRequestHandler, directory=str(dist))
    with ThreadingHTTPServer(('127.0.0.1', 0), handler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        origin = f'http://127.0.0.1:{server.server_port}'
        failures, css = [], []
        try:
            with sync_playwright() as pw:
                browser = pw.chromium.launch(executable_path=chromium_path)
                try:
                    context = browser.new_context(service_workers='block')
                    page = context.new_page()
                    page.set_default_timeout(timeout)
                    page.on('pageerror', lambda error: failures.append(f'pageerror: {error}'))
                    page.on('console', lambda msg: failures.append(f'console: {msg.text}') if msg.type == 'error' else None)
                    page.on('requestfailed', lambda req: failures.append(f'failed request: {req.url}'))

                    def route_request(route):
                        url = urlsplit(route.request.url)
                        if f'{url.scheme}://{url.netloc}' != origin:
                            failures.append(f'external request: {route.request.url}')
                            route.abort()
                        else:
                            route.continue_()

                    def response(res):
                        if res.status >= 400:
                            failures.append(f'HTTP {res.status}: {res.url}')
                        if res.request.resource_type == 'stylesheet' and res.ok:
                            css.append(res.url)

                    page.route('**/*', route_request)
                    page.on('response', response)
                    page.goto(origin, wait_until='load')
                    # Headless browser runs may not fetch the tab icon themselves.
                    icon_path = page.locator('link[rel~="icon"]').get_attribute('href')
                    if icon_path != '/favicon.svg':
                        raise AssertionError(f'Expected local favicon, got {icon_path!r}')
                    icon = page.request.get(origin + icon_path)
                    icon_type = icon.headers.get('content-type', '').split(';', 1)[0]
                    if icon.status != 200 or icon_type != 'image/svg+xml':
                        raise AssertionError(f'Favicon HTTP {icon.status}; content type {icon_type!r}')
                    expect(page.get_by_role('heading', name='Vibe Cards', exact=True)).to_be_visible(timeout=timeout)
                    expect(page.locator('.game-board')).to_be_visible(timeout=timeout)
                    expect(page.locator('.current-player-area .player-name')).to_have_text('Player 1', timeout=timeout)
                    expect(page.locator('.opponent-area .player-name')).to_have_text('AI Opponent', timeout=timeout)
                    expect(page.get_by_text('Phase: MAIN', exact=True)).to_be_visible(timeout=timeout)
                    expect(page.get_by_text('Current: Player 1', exact=True)).to_be_visible(timeout=timeout)
                    next_phase = page.get_by_role('button', name='Next Phase', exact=True)
                    expect(next_phase).to_be_enabled(timeout=timeout)
                    next_phase.click()
                    expect(page.get_by_text('Phase: BATTLE', exact=True)).to_be_visible(timeout=timeout)
                    expect(page.get_by_text('Current: Player 1', exact=True)).to_be_visible(timeout=timeout)
                    if not css:
                        raise AssertionError('No successful stylesheet request')
                    if failures:
                        raise AssertionError('\n'.join(failures))
                    print('PASS: built board, player/AI, stylesheet, favicon, Main -> Battle; no main-page errors')
                finally:
                    browser.close()
        finally:
            server.shutdown()
            thread.join(timeout=5)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dist', type=Path, default=Path(__file__).resolve().parents[2] / 'dist')
    parser.add_argument('--chromium', default=os.environ.get('CHROMIUM_PATH'))
    parser.add_argument('--timeout-ms', type=int, default=15_000)
    args = parser.parse_args()
    run(args.dist, args.chromium, args.timeout_ms)

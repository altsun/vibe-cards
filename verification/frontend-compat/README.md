# Frontend toolchain compatibility

This extends PR #18's React/TypeScript verifier and adopts the installed
`vite/internal` module identity check from relationships #48.

## Gates (run from repository root)

Use Node 24 LTS (recommended), or a runtime admitted by the package engines
range `^20.19.0 || >=22.12.0`. Node 18, 20.18, 21 and 22.11 are not supported.
The static gate has no dependencies and can run before installing anything.

```sh
node verification/frontend-compat/check.mjs --lock-only
npm ci --strict-peer-deps --engine-strict --no-audit --no-fund
npm ls --all
node verification/frontend-compat/check.mjs
npm run build
python verification/frontend-compat/check-favicon.py --dist dist
python verification/frontend-compat/check-static-build.py
```

The default verifier additionally requires real installed package metadata,
identical Vite internal-module resolution from the app and plugin, the
original React/ReactDOM checks, the actual pinned TypeScript compiler program
including `src/vite-env.d.ts` and `vite/client.d.ts`, and a successful typecheck.
It never treats missing installed dependencies as success.

For the production-bundle gameplay smoke, use Python 3.10+ and Playwright with
Chromium already installed (install into an isolated virtual environment if
needed; no project npm dependency is added):

```sh
python -m pip install playwright
python -m playwright install chromium
python verification/frontend-compat/gameplay-smoke.py
```

An existing Chromium executable can be selected with `--chromium PATH`.
Run this smoke only against a trusted, finished build, not while another
process is modifying it. The server snapshots regular files into memory
before binding to loopback, rejects symlinks and other redirected entries,
and serves only the resulting routes (no directory listings or request-time
filesystem reads). It is not a production server or a sandbox.
The harness diagnoses external requests and errors on the original Playwright
page; it is not network containment for the browser or its popups. It checks
the board, both players, stylesheet, favicon HTTP response and Main → Battle.
Errors recorded on the original page or a failed asset check fail the smoke.

The favicon checker uses only the Python standard library. It verifies one
root-local SVG icon declaration, a valid SVG root, and identical asset bytes
in source and the production bundle under the default root-hosted Vite base.
All seven negative controls must be rejected: missing asset, stale and
external href, wrong MIME declaration, duplicate link, wrong XML root and
malformed SVG. This does not establish browser rendering or network isolation;
the Chromium smoke independently checks the icon's HTTP status and MIME.

The static-build checker requires a platform that permits synthetic symlinks
in a temporary directory. It exhaustively checks the eight combinations of
three optional files, rejects missing index and linked build entries (plus a
non-regular FIFO on POSIX), and checks 12 GET/HEAD outcomes against the
production handler. The HTTP cases confirm that edits and additions after
snapshot creation are not served. All passed locally on Linux. This bounded
check assumes no concurrent filesystem changes during snapshot creation; it
does not model network isolation or Windows-specific filesystem behavior.

By default Vite 8 targets Safari/iOS 16.4 or later, unlike the Safari 14
default in Vite 6. This records a build target, not a tested Safari version;
the Chromium smoke does not verify Safari support. See [Vite 8 build targets](https://vite.dev/config/build-options#build-target) and
[Vite 6 browser support](https://v6.vite.dev/guide/build#browser-compatibility).

## Model and negative controls

The lock-only checker validates the exact Vite 8.4.2/plugin-react 6.3.1 pair,
root declarations, singleton lock locations, the known peer/engine metadata,
and reachable flat lockfile graph. The stable-numeric range interpreter is
bounded to this lockfile's grammar and rejects unsupported grammar or nested
layouts. It checks required edges and all recorded optional dependency edges;
absent optional peers are permitted. It is not a general npm resolver.

The 21 lock-only negative controls include the previous Vite 8.4.1 pin, split
upgrades, pin/resolution mismatches, an invalid peer/engine, a duplicate Vite,
four unsupported Node versions, missing native binding, incompatible
transitive dependency, orphan package, unsupported range grammar, module
identity mismatch and the four React controls from #18. The full verifier
additionally executes installed
identity and CSS declaration controls. The tests are finite property checks,
not a theorem about all possible future package graphs or gameplay rules.

## Evidence and limits for this patch

Candidate based on main `4602c59af2eec8649acc2795107a4b19b8a242cf` and the
lockfiles of #19 (`89188cceaa00d424c97ad042ac549377790a5e39`) and #20
(`e34e0b2a059b5f91b253abc7c189c44139dba88e`). The candidate incorporates the
Vite graph from #19 and the plugin graph from #20, removes plugin 4-only
packages and deduplicates identical pluginutils 1.1.1 records. All preexisting
non-dev lock records remain unchanged, including inherited missing integrity
metadata for clsx and tslib. The candidate has 79 lock records (including root)
versus 147 on main. Normalized candidate JSON length: 34013; FNV-1a-64:
`7e33becf3dfffd1c` (transcription check, not a security attestation).

Local Node 22.16.0 / npm 10.9.2: lock-only gate passed, 91 resolved edges,
18 absent optional peers, 20 negative controls rejected. Independent npm
semver comparison passed 91 edges, 1,744 version/range comparisons and 19
host-applicable engine checks. The repository has no Actions workflow under
`.github/workflows` at the audited base; none has been added automatically.

The initial lockfile was assembled from GitHub lock metadata, not regenerated
by npm. Follow-up local validation on Node 24.22.3 passed strict clean
`npm ci`, `npm ls --all`, the full installed verifier (22 rejected negative
controls), the production build, the favicon contract (seven rejected
controls), and real Chromium gameplay from Main to Battle. The favicon
returned HTTP 200 with SVG MIME; a missing-file fixture returned 404 and
the stale `/vite.svg` fixture was rejected. These are local results, not
GitHub Actions or native Safari evidence. No new CI workflow was added.

### Static URL routing follow-up

Run `python verification/frontend-compat/check-static-build.py`. The bounded
checker verifies 25 path variants and controls plus 28 GET/HEAD outcomes. Each
URL segment is decoded once, then encoded to the snapshot key. This equates
literal and percent-encoded plus without treating plus as a space, splitting
encoded slashes, or aliasing filenames containing literal percent escapes.
The offline check covers its explicit URL alphabet and a trusted finished
build; it is not a proof for arbitrary HTTP intermediaries or a network sandbox.

Root and descendant checks use non-following metadata to reject symbolic
links and Windows reparse markers observed by `lstat`, including directory
junctions, before opening the target. The same checker adds 15 finite
metadata combinations and one instrumented root check that fails if
resolution is attempted. Windows metadata is synthetic; native Windows
junctions were not exercised. The containing path and quiescent build tree
remain trusted; this is not a concurrent filesystem security boundary.
See [Python's lstat contract](https://docs.python.org/3.10/library/os.html#os.lstat).

### Vite 8.4.2 verifier follow-up (2026-12-14)

PR #27 moved the reviewed Vite pin from 8.4.1 to 8.4.2 without updating this
verifier. The candidate keeps plugin-react 6.3.1 and updates the bounded pin
oracle, adds a negative control that rejects the old 8.4.1 pin, and updates the
singleton-control fixture version.

Local Windows verification on Node 26.13.0 / npm 11.20.0:

- `node verification/frontend-compat/check.mjs --lock-only`: 79 entries, 91
  edges, 18 absent optional peers, and 21 negative controls rejected.
- Strict `npm ci`, `npm ls --all`, the full installed verifier for the React
  19.3.1 pair and TypeScript 7.0.2, production `vite build`, and
  `check-favicon.py` passed; the full verifier rejected 23 negative controls
  in total.
- `check-static-build.py` was not executable on this Windows host because
  creating synthetic symlinks requires `SeCreateSymbolicLinkPrivilege`
  (`WinError 1314`). That POSIX check and browser gameplay smoke remain
  unverified locally.

This is bounded, reproducible model checking of the pinned lock/peer/engine
properties and negative controls; it is not a proof of npm resolver semantics,
the live registry, or arbitrary future dependency graphs.

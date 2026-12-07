# React and TypeScript compatibility

Run from the repository root:

```sh
npm ci
node verification/frontend-compat/check.mjs
npm run build
```

**Properties.** The package manifest and lockfile describe one aligned React
19 / ReactDOM 19 pair, with one resolved root copy of each and an exact
installed version accepted by ReactDOM's declared peer range. The pinned
TypeScript 7 compiler loads the source and Vite client ambient declarations
in its actual project and typechecks the app (including the existing CSS
side-effect import).

**Method.** Compute React and ReactDOM's lockfile copy sets and compare each
against the singleton root location. Root manifest, lockfile declaration and
resolution, and installed package metadata must agree. For this pinned peer
range `^x.y.z`, the exact matching version `x.y.z` is its inclusive lower
bound. For CSS declarations, run the project's pinned compiler, check the
resolved file set, then run its full typecheck. The five negative controls
reject a React 18/19 pin mismatch, a stale locked resolution, a second React
copy, an incompatible peer range, and omission of the Vite client declaration.

**Result.** React and ReactDOM both resolve to 19.3.1; TypeScript 7.0.2
accepts the real app with the declarations present. The checker rejects all
five negative controls and the production build succeeds locally.

**Limits.** The dependency claim applies to this npm lockfile and its
installation, not every package manager or future release. The compiler check
does not prove that any arbitrary CSS path exists (the Vite build checks the
actual App.css import), browser rendering correctness, or game-rule behavior.

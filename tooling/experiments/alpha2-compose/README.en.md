# Manual Linux alpha.2 composition experiment

[中文](README.md)

The complete Linux chain has not run. Passing plan tests is not a successful runtime build. Formal composition, pins, Node configuration and release workflows stay unchanged.

Use a clean committed Linux checkout, Node 24.22.3 and npm 11.20.0:

```sh
python3 -I -B tooling/experiments/alpha2-compose/run-alpha2-compose-experiment.py \
  --repo "$PWD" --work "$RUNNER_TEMP/alpha2-compose-experiment" \
  --node "$(command -v node)" --npm /absolute/pinned/npm/bin/npm-cli.js
```

Alternatively dispatch `Alpha2 composition experiment` in Actions. The workflow has read-only contents permission, uses no secrets and publishes nothing.

Actual stages: fresh locked installation and retirement verification → external patch recording and fresh verification → real prepared receipt → RE2/just-bash → shared composition → iOS specialization/import audit. The experimental recipe consistently adds `--bin-links=false`; installed links are not deleted and tree/permission checks remain strict. Original contract and omission fixtures are SHA-checked before use.

Exit statuses:

- `0`: separately reviewed final iOS omissions and SHA were supplied and every composition/audit stage passed. Native, device and release acceptance remain separate.
- `1`: an actual stage failed; original stdout, stderr, exit status and input identities are retained.
- `3`: shared composition passed but final iOS review inputs are absent. A review-only specialized tree, full file hash inventory and empty-exception audit report are produced with `passed=false`. No exceptions or final runtime are generated automatically.

No final iOS omissions have been approved. Uploaded evidence includes logs, reports and full file identities, but not the entire review-only expanded tree. Source inspection requires the original runner directory or reconstruction with the same recipe. A review ZIP is not a final runtime and is never published to Releases.

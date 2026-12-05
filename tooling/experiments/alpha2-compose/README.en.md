# Manual Linux alpha.2 composition experiment

[中文](README.md)

The complete Linux chain has not run. Run `47020177295` exited before installation with `Contract lock identity differs`: the original fixture records Windows CRLF lock identities, while Linux checkout uses Git blob LF bytes. Passing plan tests is not a successful runtime build. Formal composition, pins, Node configuration and release workflows stay unchanged.

Use a clean committed Linux checkout, Node 24.22.3 and npm 11.20.0:

```sh
python3 -I -B tooling/experiments/alpha2-compose/run-alpha2-compose-experiment.py \
  --repo "$PWD" --work "$RUNNER_TEMP/alpha2-compose-experiment" \
  --node "$(command -v node)" --npm /absolute/pinned/npm/bin/npm-cli.js
```

Alternatively dispatch `Alpha2 composition experiment` in Actions; a push to `main` changing this experiment directory or its workflow also triggers it. The entry requires committed inputs and a clean checkout. The workflow has read-only contents permission, uses no secrets and publishes nothing.

Actual stages: fresh locked installation and retirement verification → external patch recording and fresh verification → real prepared receipt → RE2/just-bash → shared composition → iOS specialization/import audit. The experimental recipe consistently adds `--bin-links=false`; installed links are not deleted and tree/permission checks remain strict. Original contract and omission fixtures are SHA-checked before use.

The derived experimental contract also pins the following reviewed Git blob LF SHA-256 identities. The original composition fixture `194d4294008124153dac088cd784cdd15bb702b24e26f1cb76beccea8a10741b` and omissions fixture `6ff0ffd7cd7e73f0336b6d17bbc1e8dc58ba2dbd432f0398bedb0496990fc6aa` retain their original bytes.

| Lock file | Approved Linux LF SHA-256 |
|---|---|
| `runtime/locks/dsh-0.2.3-alpha.2/package-lock.json` | `aef7b5b4ab6725496de093a6416000b6bbfdc7b7c0eb302ba2ce24510b35c821` |
| `runtime/ohos/process/package-lock.json` | `5a815fc00cafc62fca834fe3e2abf6792bd3263c1a386cb2948d6a4063ed8f30` |

`contract-recipe-change.json` records both lock SHA before/after pairs, the appended `--bin-links=false`, and the actual saved experimental contract SHA. Runtime verification still compares exact hashes of raw lock bytes: CRLF or any unknown bytes fail, with no newline normalization or automatic rehash-and-accept. Regression tests read blobs directly with `git show HEAD:<path>` and compare them independently against the derived contract; host CRLF worktrees do not supply Linux identities.

Exit statuses:

- `0`: separately reviewed final iOS omissions and SHA were supplied and every composition/audit stage passed. Native, device and release acceptance remain separate.
- `1`: an actual stage failed; original stdout, stderr, exit status and input identities are retained.
- `3`: shared composition passed but final iOS review inputs are absent. A review-only specialized tree, full file hash inventory and empty-exception audit report are produced with `passed=false`. No exceptions or final runtime are generated automatically.

Final iOS omissions were individually reviewed against actual importer bytes from run `47037906742`. The workflow supplies this exact fixture and SHA by default; importer changes require renewed review, and unknown or static missing imports still fail. Running the runner directly without final omissions retains the review-pending path. Evidence includes logs, reports and file identities; after successful audit the workflow uploads `ios-final/runtime.zip`. Review trees are not release products and nothing is automatically published to Releases.

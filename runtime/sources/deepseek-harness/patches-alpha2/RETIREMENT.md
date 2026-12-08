# Retirement registry — upstream-satisfied patches (alpha.2)

> **Status: prototype, not yet consumed.** This registry is recorded and
> independently verified, but the composition gate does not read it yet
> (`compose-runtime.py` reads pins/target-report; `rtbuild.py` has no schema-3
> consumer). Nothing here skips a patch in the ordered scan, and no row claims
> formal retirement until the composition gate consumes it. Future composition
> integration must validate the registry against the pristine prefix and bind
> its identity to the target-report/composition digest; missing, tampered, or
> unaccepted entries must fail.

## What "upstream-satisfied" means

An upstream-satisfied patch is one whose reviewed regression suite passes on
the **unpatched** alpha.2 npm lock tree. The lock tree already ships whatever
the patch used to add; the patch adds nothing the lock tree lacks, so porting
it would be a no-op diff or a fabrication. Retirement is a recorded, versioned
decision — not a skipped scan entry and not a deleted file.

Two patches are upstream-satisfied at `0.2.3-alpha.2`:

| Patch | Status | Evidence |
|---|---|---|
| `zzzzzzzzzzzzzzzz-read-line-cr-truncation.diff` | upstream-satisfied | 18-case regression passes on the pristine lock tree |
| `zzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzz-fs-parent-kind.diff` | upstream-satisfied | 12-case regression passes on the pristine lock tree |

One patch is **pending manual review** — not retired:

| Patch | Status | Why not retired |
|---|---|---|
| `zzzzzzzzzz-agent-team-input-recovery.diff` | pending-manual-review (`verified: false`, NOT consumable) | The investigation proves only that the old target (`dsh-experimental-agent-team`) disappeared after the rename to `dsh-agent-team`. It does **not** prove the original invariants — full-log folding, child-owned suffix acceptance, removed-but-unsettled claims, settlement/cancel recovery — still hold under the new API. True retirement needs either new-API semantic tests bound to the investigated module hash, or an explicit maintainer decision to retire by intent. |

## Why old patches stay

`runtime/patches/` is the patch history for every DSH version the runtime still
builds. Old patch files stay byte-identical: the pins for earlier versions keep
referencing them, and the ordered scan (`list-patch-drift.py`) reports them
honestly as blocked on alpha.2 rather than silently dropping them. The registry
(`retirement-decisions.json`, schema 3) is the only artifact that records *why*
these patches no longer need a port at this version — and for the pending row,
that the question is still open.

## How the composition gate will consume the registry (future work)

When the alpha.2 composition registers pins, the gate will read
`retirement-decisions.json` and require:

1. `identity` matches the composed prefix (source sha256, LF-canonical lock
   package.json / package-lock.json / manifest sha256, prefix tree digest) —
   the same identity `lock_identity()` binds today.
2. Every `upstream-satisfied` row carries executed regression evidence
   (returnCode 0, TAP counts equal to the pinned expected tests, output/stderr
   sha256) recorded on an engine-supported Node version.
3. Pending rows verify as `false` and are never consumable: the gate must not
   skip a patch on pending evidence.
4. Retired patches are **excluded from the alpha.2 patch set** — not applied,
   not deleted, simply not selected for this version's target set.

Nothing in this file authorizes skipping a patch in the ordered scan to fake a
green chain: the scan stays read-only and truthful; retirement is consumed only
at the composition boundary, which does not exist yet.

## Hash policy (cross-platform)

Repository text inputs (manifest, patches, tests) bind the **LF-canonical**
sha256: Git's Windows checkout converts text to CRLF, and binding raw bytes
would make a registry recorded on Windows unverifiable on Linux. npm-produced
prefix modules and binaries keep their original raw bytes. The registry
declares `"newline": "LF"` and `validate_retirement` enforces it.

## Cross-platform digests and non-compatibility with schema 2 receipts

The retirement identity binds the LF-canonical manifest/lock hashes and the
prefix tree digest computed with POSIX relative-path ordering. Both choices
exist because a Windows CRLF checkout and a Linux LF checkout of the same
repository bytes must produce the same identity.

This is **not backward-compatible** with the older schema 2 lock receipts
(`lock-upstream-decisions.json` recorded before these changes): those bound
the raw manifest hash and the platform-dependent `sorted(Path)` tree order,
so a registry recorded on Windows no longer re-verifies as-is. Re-record
(schema 2 and schema 3 alike) on the current checkout; the CI migration
report already records a fresh registry on the Linux prefix rather than
trusting committed Windows bytes.

The same POSIX ordering change to `engine_source.tree_digest` affects
`source-build.json` receipts that embed a tree digest: those receipts must be
re-recorded (a rebuilt prefix) rather than re-validated against the old digest.

## Honest boundary

Retirement proves the reviewed regressions on the pristine npm lock tree. It is
**not** a full-host proof: no Flutter app, no bridge round, no device, no real
model. A retired patch's behavior is covered by its own regression suite against
the lock tree; anything beyond that (host integration, physical device) remains
outside this evidence and is verified separately.

Node evidence must come from an engine-supported version (`engine_source.supported_node`);
a registry recorded on an unsupported Node (e.g. below the supported minor)
cannot be consumed.

## Reproducing

```bash
python3 -B runtime/sources/deepseek-harness/patches-alpha2/validate-retirement.py \
  --prefix <pristine-alpha.2-prefix> --node "$(command -v node)" --record \
  --investigation <agent-team investigation json>
python3 -B runtime/sources/deepseek-harness/patches-alpha2/validate-retirement.py \
  --prefix <pristine-alpha.2-prefix> --verify
```

`--record` runs the 18 + 12 reviewed cases on the pristine prefix, records the
pending row with its investigation, and writes the registry only after
`validate_retirement` passes; `--verify` re-validates an existing registry
against the current prefix. The registry is uploaded as the `retirement-decisions`
artifact by the opt-in Linux migration report — which records a fresh registry
on the Linux prefix rather than trusting the committed Windows bytes.

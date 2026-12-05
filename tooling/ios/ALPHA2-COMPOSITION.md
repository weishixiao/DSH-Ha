# alpha.2 iOS expanded-payload entry

`compose-alpha2.py` accepts an already-composed, fully patched shared expanded tree.
It is an isolated specialization/audit/publication entry, **not** a replacement for
`prepare-inputs.py` or an npm-prefix source composer. The OHOS default contract and
patch pins remain unchanged.

```sh
python3 -I -B tooling/ios/compose-alpha2.py \
  --expanded /build/shared/expanded/dsh-runtime \
  --node /tools/node \
  --esbuild-prefix /tools/build-tools \
  --dynamic-omissions /build/reviewed-final-ios-omissions.json \
  --out /build/ios-alpha2
```

The source must declare DSH `0.2.3-alpha.2` and Node `24.22.3`; its actual DSH
package and host Node-version file must agree. Every manifest hash, size and path,
plus the complete payload file set, is checked. Shared `Composer.add` restages the
verified files (including its native/executable byte checks), existing iOS
specialization creates the archive through shared ZIP32 round-trip validation,
and `audit-imports.mjs` audits the final iOS payload before atomic publication.
Use the existing fixed esbuild `0.27.3` build-tools prefix. The omissions file must
contain reviewed **final iOS importer** hashes: no missing import is ignored and no
allowlist is generated automatically. Output contains `runtime.zip`, the expanded
iOS tree, `input-files.json`, `imports-report.json` and `ios-report.json`.

For alpha.2 only, the specialization drops the removed `dsh-office-to-pdf` seam
when neither the manifest nor disk contains that retired module. Its unexpected
presence is an error. Old engine versions retain the original Office seam and
all other diagnostic/attachment/activity/guest anchors stay strict.

Local verification:

```sh
python3 tooling/ios/test-compose-alpha2.py -v
python3 tooling/ios/test-network-specialization.py -v
python3 -m unittest runtime.tests.test_ios_seams runtime.tests.test_composition_inputs -v
```

The entry tests exercise real Composer/archive code with a deliberately small
source fixture. They substitute the large mobile specializer and import-audit
process to test publication ordering/failure cleanup; they do not prove a complete
alpha.2 mobile build. The full shared patched tree, final-iOS omission review,
actual imports audit, native linking and target-device execution remain separate
integration gates. This entry cannot produce those upstream inputs itself.

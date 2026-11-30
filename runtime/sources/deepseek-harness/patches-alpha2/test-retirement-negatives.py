"""Negative tests for the retirement registry (agent-14 review fixes).

Run from anywhere; reads the recorded registry next to this file:
  python3 -B runtime/sources/deepseek-harness/patches-alpha2/test-retirement-negatives.py [--prefix PREFIX]

Reads only; writes nothing anywhere. In-memory tampering only.
"""
import argparse, copy, hashlib, importlib.util, json, pathlib, sys

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parents[3]
spec = importlib.util.spec_from_file_location('d', REPO / 'runtime/lib/engine_patch_decisions.py')
d = importlib.util.module_from_spec(spec); spec.loader.exec_module(d)
DEFAULT_PREFIX = pathlib.Path(r'E:\default-workspace\artifacts\lock-tree-fresh')

fails = []
def expect_value_error(label, fn, reason):
    """Only ValueError with the expected reason counts as a pass."""
    try:
        fn()
    except ValueError as e:
        if reason in str(e):
            print('PASS (rejected):', label, '->', str(e)[:70])
            return
        fails.append(label + '(wrong reason: ' + str(e)[:40] + ')')
        print('FAIL (wrong reason):', label, '->', str(e)[:70])
        return
    fails.append(label)
    print('FAIL (accepted or non-ValueError):', label)

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--prefix', type=pathlib.Path, default=DEFAULT_PREFIX)
args = parser.parse_args()
PREFIX = args.prefix
REG = json.loads((HERE / 'retirement-decisions.json').read_text(encoding='utf-8'))

# 1. tamper: a TEST patch flipped to obsolete
doc = copy.deepcopy(REG)
for row in doc['retirements']:
    if row['patch'] in d.RETIREMENT_TESTS:
        row['status'] = 'obsolete'
        row['evidence'] = {'investigation': {'schema': 1, 'patch': row['patch']}}
expect_value_error('test-patch flipped to obsolete', lambda: d.validate_retirement(doc, PREFIX), 'non-upstream-satisfied')

# 2. tamper: pending row flipped to upstream-satisfied
doc = copy.deepcopy(REG)
for row in doc['retirements']:
    if row['patch'] in d.RETIREMENT_PENDING:
        row['status'] = 'upstream-satisfied'
expect_value_error('pending row flipped to upstream-satisfied', lambda: d.validate_retirement(doc, PREFIX), 'invalid status')

# 3. tamper: unsupported Node (below supported minor)
doc = copy.deepcopy(REG)
for row in doc['retirements']:
    if row['patch'] in d.RETIREMENT_TESTS:
        row['evidence']['nodeVersion'] = 'v24.21.0'
expect_value_error('unsupported Node v24.21.0', lambda: d.validate_retirement(doc, PREFIX), 'Retirement regression evidence differs')

# 4. tamper: tampered output sha
doc = copy.deepcopy(REG)
for row in doc['retirements']:
    if row['patch'] in d.RETIREMENT_TESTS:
        row['evidence']['outputSha256'] = '0' * 64
expect_value_error('tampered output sha', lambda: d.validate_retirement(doc, PREFIX), 'Retirement regression evidence differs')

# 5. unknown patch entry
doc = copy.deepcopy(REG)
doc['retirements'].append({'patch': 'zzzz-not-a-patch.diff', 'status': 'upstream-satisfied',
                           'reason': 'x', 'patchSha256': '0' * 64,
                           'evidence': {'identity': doc['identity'], 'test': None}})
expect_value_error('unknown patch entry', lambda: d.validate_retirement(doc, PREFIX), 'Invalid or duplicate')

# 6. duplicate entry
doc = copy.deepcopy(REG)
doc['retirements'].append(copy.deepcopy(doc['retirements'][0]))
expect_value_error('duplicate entry', lambda: d.validate_retirement(doc, PREFIX), 'Invalid or duplicate')

# 7. missing entry
doc = copy.deepcopy(REG)
doc['retirements'] = [r for r in doc['retirements'] if r['patch'] not in d.RETIREMENT_TESTS]
expect_value_error('missing test entry (incomplete)', lambda: d.validate_retirement(doc, PREFIX), 'incomplete')

# 8. newline policy violation
doc = copy.deepcopy(REG)
doc['newline'] = 'CRLF'
expect_value_error('newline policy CRLF', lambda: d.validate_retirement(doc, PREFIX), 'LF newline policy')

# 9. identity tamper
doc = copy.deepcopy(REG)
doc['identity'] = dict(doc['identity'])
doc['identity']['sourceSha256'] = 'f' * 64
expect_value_error('identity source sha tamper', lambda: d.validate_retirement(doc, PREFIX), 'identity differs')

# 10. pending evidence carrying regression fields
doc = copy.deepcopy(REG)
for row in doc['retirements']:
    if row['patch'] in d.RETIREMENT_PENDING:
        row['evidence']['returnCode'] = 0
expect_value_error('pending row carrying regression fields', lambda: d.validate_retirement(doc, PREFIX), 'Pending retirement evidence differs')

# positive: untampered registry verifies, pending stays false
result = d.validate_retirement(REG, PREFIX)
pending_ok = result['zzzzzzzzzz-agent-team-input-recovery.diff']['verified'] is False
test_ok = all(v['verified'] for k, v in result.items() if k in d.RETIREMENT_TESTS)
print('positive verify: pending=false', pending_ok, '| test rows verified', test_ok)
if not (pending_ok and test_ok):
    fails.append('positive')

# 11. CRLF fixture, in memory: LF-canonical of the repo bytes == canonical of a
# CRLF rendering of the SAME logical text; raw hashes differ; no file writes.
name = 'zzzzzzzzzzzzzzzz-read-line-cr-truncation.diff'
repo_bytes = (REPO / 'runtime/patches' / name).read_bytes()
lf_bytes = repo_bytes.replace(b'\r\n', b'\n')          # logical LF text
crlf_bytes = lf_bytes.replace(b'\n', b'\r\n')          # CRLF rendering of same text
repo_canonical = d.canonical_sha(REPO / 'runtime/patches' / name)
lf_sha = hashlib.sha256(lf_bytes).hexdigest()
crlf_sha = hashlib.sha256(crlf_bytes).hexdigest()
canon_lf = hashlib.sha256(lf_bytes).hexdigest()
canon_crlf = hashlib.sha256(crlf_bytes.replace(b'\r\n', b'\n')).hexdigest()
if not (canon_lf == canon_crlf == repo_canonical and lf_sha != crlf_sha):
    fails.append('crlf fixture')
    print('FAIL: CRLF fixture canonical/raw assertions')
else:
    print('PASS: CRLF fixture canonical equal (%s...) raw differs, in memory' % canon_lf[:12])

print('FAILURES:', fails if fails else 'none')
sys.exit(1 if fails else 0)

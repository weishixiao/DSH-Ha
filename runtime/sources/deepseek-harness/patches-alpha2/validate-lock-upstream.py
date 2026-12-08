#!/usr/bin/env python3
"""Record or verify executed filesystem upstream-satisfied evidence on an npm lock tree."""
import argparse
import importlib.util
import json
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
spec = importlib.util.spec_from_file_location('lock_decisions', REPO / 'runtime/lib/engine_patch_decisions.py')
decisions = importlib.util.module_from_spec(spec)
spec.loader.exec_module(decisions)

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prefix', required=True, type=Path)
    parser.add_argument('--node', default='node')
    parser.add_argument('--record', action='store_true')
    parser.add_argument('--evidence', type=Path, default=decisions.LOCK_DECISIONS)
    args = parser.parse_args()
    if args.record:
        document = decisions.record_lock(args.prefix, args.node, args.evidence)
    else:
        document = json.loads(args.evidence.read_text(encoding='utf-8'))
    print(json.dumps(decisions.validate_lock(document, args.prefix), sort_keys=True))

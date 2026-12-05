#!/usr/bin/env python3
"""Record or verify the versioned upstream-satisfied retirement registry."""
import argparse
import importlib.util
import json
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
spec = importlib.util.spec_from_file_location('decisions', REPO / 'runtime/lib/engine_patch_decisions.py')
decisions = importlib.util.module_from_spec(spec)
spec.loader.exec_module(decisions)

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prefix', required=True, type=Path)
    parser.add_argument('--node', default='node')
    parser.add_argument('--record', action='store_true')
    parser.add_argument('--verify', action='store_true')
    parser.add_argument('--evidence', type=Path, default=decisions.RETIREMENT)
    parser.add_argument('--investigation', type=Path, help='Obsolete-retirement investigation evidence JSON')
    args = parser.parse_args()
    if not args.record and not args.verify:
        parser.error('choose --record or --verify')
    if args.record:
        document = decisions.record_retirement(args.prefix, args.node, args.evidence, investigation_path=args.investigation)
    else:
        document = json.loads(args.evidence.read_text(encoding='utf-8'))
    print(json.dumps(decisions.validate_retirement(document, args.prefix), sort_keys=True))

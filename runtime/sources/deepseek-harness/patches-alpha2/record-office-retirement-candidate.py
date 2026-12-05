#!/usr/bin/env python3
"""Opt-in Office schema3 candidate producer; never updates the default registry.

Requires an external fresh work directory and explicit external evidence output.
Runs the original filesystem suites plus actual OfficeKit 4/1/1 on the supplied
immutable pristine tree. Agent-team remains pending and is never skipped.
"""
import argparse
import importlib.util
from pathlib import Path
import sys
sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
spec = importlib.util.spec_from_file_location('office_registry_producer', ROOT / 'runtime/lib/engine_patch_decisions.py')
decisions = importlib.util.module_from_spec(spec); spec.loader.exec_module(decisions)


def absolute(value):
    path = Path(value)
    if not path.is_absolute(): raise argparse.ArgumentTypeError('Absolute path required')
    return path


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    for key in ('prefix','node','work-dir','evidence-out'):
        p.add_argument('--'+key, type=absolute, required=True)
    a=p.parse_args(argv)
    prefix,node=a.prefix.resolve(strict=True),a.node.resolve(strict=True)
    work,destination=a.work_dir.resolve(),a.evidence_out.resolve()
    for output in (work,destination):
        if output.is_relative_to(prefix) or prefix.is_relative_to(output) or output.is_relative_to(ROOT):
            p.error('Outputs must be external and disjoint from pristine prefix')
    if work.exists() or destination.exists(): p.error('Fresh work and new evidence output required')
    destination.parent.mkdir(parents=True,exist_ok=True)
    document=decisions.record_retirement(prefix,str(node),destination,ROOT,
        include_office=True,office_work=work)
    result=decisions.validate_retirement(document,prefix,ROOT)
    print('Office candidate recorded; agent-team pending='+str(result[next(iter(decisions.RETIREMENT_PENDING))]['verified'] is False))
    return 0

if __name__=='__main__':raise SystemExit(main())

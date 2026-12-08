"""Explicit schema-3 consumption shared by patch-dsh and composition.

Never guesses a registry from repository state. Pristine evidence is supplied
separately from a mutable application prefix; pending rows remain selected.
"""
import hashlib
import importlib.util
import json
from pathlib import Path


def consume(names, version, registry=None, pristine=None, root=None):
    if registry is None and pristine is None:
        return list(names), None
    if registry is None or pristine is None:
        raise ValueError('Retirement registry and pristine prefix must be supplied together')
    root = Path(root).resolve(strict=True)
    registry, pristine = Path(registry).resolve(strict=True), Path(pristine).resolve(strict=True)
    if registry.is_relative_to(pristine):
        raise ValueError('Retirement registry must be outside pristine prefix')
    spec = importlib.util.spec_from_file_location('retirement_consumer_decisions', root / 'runtime/lib/engine_patch_decisions.py')
    decisions = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(decisions)
    if version != decisions.LOCK_VERSION:
        raise ValueError('Retirement consumer version differs')
    raw = registry.read_bytes()
    document = json.loads(raw.decode('utf-8'))
    verified = decisions.validate_retirement(document, pristine, root)
    return select(names, document, verified, hashlib.sha256(raw).hexdigest())


def select(names, document, verified, registry_sha):
    """Pure selection: no pending entry can disappear by a target-set edit."""
    if len(names) != len(set(names)):
        raise ValueError('Duplicate selected patch')
    rows = {row['patch']: row for row in document['retirements']}
    if set(verified) != set(rows) or not set(rows).issubset(names):
        raise ValueError('Retirement entries must remain declared in the selected target set')
    consumed, pending = [], []
    for name in names:
        if name not in rows:
            continue
        row, result = rows[name], verified[name]
        if result['verified']:
            if row['status'] != 'upstream-satisfied':
                raise ValueError('Only upstream-satisfied evidence can be consumed')
            consumed.append(name)
        else:
            if row['status'] != 'pending-manual-review':
                raise ValueError('Unverified retirement has an unexpected status')
            pending.append(name)
    binding = {'schema': 1, 'registrySha256': registry_sha,
               'identity': document['identity'], 'consumed': consumed, 'pending': pending}
    return [name for name in names if name not in consumed], binding

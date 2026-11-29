#!/usr/bin/env python3
from __future__ import annotations
import argparse, importlib.util, json
from pathlib import Path
ALPHA2_DSH='0.2.3-alpha.2'
ALPHA2_NODE='26.13.1'
IOS_ENTRIES=('runtime/ios/image/ios-sharp.cjs','runtime/ios/process/worker-env.mjs','runtime/ios/storage/relocate.mjs','runtime/ios/storage/preload.mjs','runtime/ios/guest/preload-selector.cjs','runtime/ios/guest/overrides.mjs','runtime/ios/guest/bootstrap.mjs','runtime/ios/guest/suspended.mjs','runtime/ios/guest/native-channel.mjs','runtime/ios/guest/channel.mjs','runtime/ios/guest/paths.mjs','runtime/ios/guest/provider.mjs','runtime/ios/guest/route.mjs','runtime/ios/guest/file-paths.mjs','runtime/ios/guest/delivery.mjs','runtime/ios/guest/metadata.mjs','runtime/ios/guest/cleanup-budget.mjs','runtime/ios/guest/virtual-filesystem.mjs')
def _module(name,path):
    spec=importlib.util.spec_from_file_location(name,path)
    if spec is None or spec.loader is None: raise ImportError(f'cannot load {path}')
    mod=importlib.util.module_from_spec(spec); spec.loader.exec_module(mod); return mod
def expanded_source(source):
    source=source.resolve(strict=True)
    if (source/'manifest.json').is_file() and (source/'files').is_dir(): return source
    candidate=source/'expanded/dsh-runtime'
    if (candidate/'manifest.json').is_file() and (candidate/'files').is_dir(): return candidate
    raise ValueError('--source must be expanded runtime tree or composition output')
def validate_alpha2(source,target='ios'):
    manifest=json.loads((source/'manifest.json').read_text(encoding='utf-8'))
    if target!='ios': raise ValueError('iOS alpha2 entry requires --target ios')
    if manifest.get('dshVersion')!=ALPHA2_DSH: raise ValueError(f'alpha2 composition requires DSH {ALPHA2_DSH}')
    if manifest.get('nodeVersion')!=ALPHA2_NODE: raise ValueError(f'alpha2 composition requires Node {ALPHA2_NODE}')
    return manifest
def compose(source,out,target='ios'):
    source=expanded_source(source); validate_alpha2(source,target)
    root=Path(__file__).resolve().parents[2]
    specialize=_module('ios_specialize_alpha2',Path(__file__).with_name('specialize-runtime.py'))
    composer=_module('shared_composition_alpha2',root/'runtime/ohos/package/compose-runtime.py')
    specialize.specialize(source,out,composer)
    manifest_path=out/'expanded/dsh-runtime/manifest.json'; manifest=json.loads(manifest_path.read_text(encoding='utf-8'))
    paths={row['path'] for row in manifest.get('files',[])}; missing=[name for name in IOS_ENTRIES if name not in paths]
    if missing: raise ValueError('iOS alpha2 entries missing: '+', '.join(missing))
    report_path=out/'ios-report.json'; report=json.loads(report_path.read_text(encoding='utf-8'))
    report.update({'target':target,'dshVersion':manifest['dshVersion'],'nodeVersion':manifest['nodeVersion'],'entries':sorted(p for p in paths if p.startswith('runtime/ios/'))})
    report_path.write_text(json.dumps(report,ensure_ascii=False,sort_keys=True,indent=2)+'\n',encoding='utf-8'); return report
def main():
    parser=argparse.ArgumentParser(); parser.add_argument('--source',type=Path,required=True); parser.add_argument('--target',choices=['ios'],required=True); parser.add_argument('--out',type=Path,required=True); args=parser.parse_args()
    try: report=compose(args.source,args.out,args.target)
    except (OSError,ValueError,KeyError,json.JSONDecodeError) as error: print(f'iOS alpha2 composition refused: {error}'); return 2
    print(json.dumps({k:report[k] for k in ('target','dshVersion','nodeVersion','runtimeVersion')})); return 0
if __name__=='__main__': raise SystemExit(main())
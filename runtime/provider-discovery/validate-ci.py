#!/usr/bin/env python3
"""Readonly receipt consumer: validate generated files then invoke reviewed behavior.

Receipt paths are relative to the receipt's fresh external work root. No local
operator path, generated script or build command is evaluated from receipt data.
"""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys


def sha(raw):return hashlib.sha256(raw).hexdigest()


def verified_receipt(path):
 root=path.parent.resolve();data=json.loads(path.read_text(encoding='utf-8'))
 if data.get('recovered') or data.get('beforeUnavailable'):raise ValueError('Recovered diagnostic receipt is not fresh preparation acceptance')
 if (data.get('schema')!=2 or data.get('passed') is not True or data.get('prefixUnchanged') is not True
     or data.get('generatorRecipeUnchanged') is not True
     or data.get('generatorRecipeInputs')!=data.get('generatorRecipeInputsAfter')
     or data.get('executablesBefore')!=data.get('executablesAfter')):raise ValueError('Preparation receipt lacks stable complete binding')
 for relative,digest in data['files'].items():
  p=(root/relative).resolve()
  if not p.is_relative_to(root) or not p.is_file() or sha(p.read_bytes())!=digest:raise ValueError('Receipt artifact mismatch: '+relative)
 if set(data.get('outputs',{}))!={'repro-a','repro-b'}:raise ValueError('Both actual reproduction outputs required')
 required={'typert.host.js','typert.host.d.ts','typert.remote-client.js','typert.remote-client.d.ts','remotes-client.js'}
 actual_outputs={}
 for label,expected in data['outputs'].items():
  if set(expected)!=required:raise ValueError('Incomplete output set: '+label)
  actual_outputs[label]={}
  for name,digest in expected.items():
   relative=label+'/out/'+name
   if data['files'].get(relative)!=digest:raise ValueError('Actual output missing from bound files: '+relative)
   actual_outputs[label][name]=sha((root/relative).read_bytes())
  if actual_outputs[label]!=expected:raise ValueError('Actual reproduction differs: '+label)
 if actual_outputs['repro-a']!=actual_outputs['repro-b']:raise ValueError('Fresh actual outputs differ')
 paths={}
 for key,relative in data['paths'].items():
  p=(root/relative).resolve(strict=True)
  if not p.is_relative_to(root):raise ValueError('Receipt path escape')
  paths[key]=p
 return data,paths


def prefix_binding(common,prefix,data):
 actual,_=common.fingerprint(prefix)
 expected=data.get('prefixAfterSha256')
 if actual!=expected:raise ValueError('Behavior prefix differs from generating prefix')
 return {'expectedGeneratingPrefixSha256':expected,'actualBehaviorPrefixSha256':actual,'matched':True}


def absolute(value):
 p=Path(value)
 if not p.is_absolute():raise argparse.ArgumentTypeError('Absolute path required')
 return p


def main(argv=None):
 parser=argparse.ArgumentParser(description=__doc__)
 for name in ('repo','prefix','node','receipt','report','work-dir'):parser.add_argument('--'+name,type=absolute,required=True)
 a=parser.parse_args(argv);repo,prefix,node,receipt=(p.resolve(strict=True) for p in (a.repo,a.prefix,a.node,a.receipt));report,work=a.report.resolve(),a.work_dir.resolve()
 data,paths=verified_receipt(receipt)
 receipt_sha=sha(receipt.read_bytes())
 import importlib.util
 helper=repo/'runtime/sources/deepseek-harness/patches-alpha2/validate-reviewed-terminal.py'
 if data['recipeInputs'].get(helper.relative_to(repo).as_posix())!=sha(helper.read_bytes()):raise ValueError('Fingerprint helper is not bound to receipt')
 spec=importlib.util.spec_from_file_location('provider_receipt_fingerprint',helper);common=importlib.util.module_from_spec(spec);spec.loader.exec_module(common)
 bound_prefix=prefix_binding(common,prefix,data)
 if sha(node.read_bytes())!=data['node']['sha256']:raise ValueError('Behavior Node differs from generating Node')
 source_manifest=repo/'runtime/sources/deepseek-harness/source.json'
 if json.loads(source_manifest.read_text())['sha256']!=data['source']['archiveSha256']:raise ValueError('Repository source differs from receipt')
 for relative,digest in data['recipeInputs'].items():
  p=(repo/relative).resolve()
  if not p.is_relative_to(repo) or sha(p.read_bytes())!=digest:raise ValueError('Recipe input changed: '+relative)
 for relative,digest in data['generatorRecipeInputs'].items():
  p=(repo/'runtime/provider-discovery'/relative).resolve()
  if not p.is_relative_to(repo/'runtime/provider-discovery') or sha(p.read_bytes())!=digest:raise ValueError('Generator recipe changed: '+relative)
 args=[sys.executable,'-I','-B',str(repo/'runtime/sources/deepseek-harness/patches-alpha2/validate-reviewed-provider-discovery.py'),
 '--prefix',str(prefix),'--node',str(node),'--report',str(report),'--work-dir',str(work),
 '--generation-work',str(paths['generationWork']),'--generation-source',str(paths['generationSource']),'--generation-tools',str(paths['generationTools'])]
 # Existing gate controls credential-free environment and prefix/input snapshots.
 completed=subprocess.run(args,check=False)
 verified_receipt(receipt)
 if sha(receipt.read_bytes())!=receipt_sha:raise ValueError('Generation receipt changed during behavior validation')
 prefix_binding(common,prefix,data)
 document=json.loads(report.read_text(encoding='utf-8'))
 document['generationReceiptBinding']={**bound_prefix,'receiptSha256':receipt_sha,'receiptSchema':data['schema'],
  'nodeSha256':data['node']['sha256'],'npmCliSha256':data['npm']['cliSha256'],'actualOutputsReverified':True}
 report.write_text(json.dumps(document,indent=2,ensure_ascii=True)+'\n',encoding='utf-8')
 return completed.returncode


if __name__=='__main__':raise SystemExit(main())

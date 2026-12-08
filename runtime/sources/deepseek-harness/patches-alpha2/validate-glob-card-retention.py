#!/usr/bin/env python3
"""Apply glob port and neighboring search patches to a temporary actual module."""
import argparse,hashlib,importlib.util,json,os,subprocess,tempfile
from pathlib import Path
HERE=Path(__file__).resolve().parent
REPO=HERE.parents[3]
def main():
 p=argparse.ArgumentParser();p.add_argument('--prefix',type=Path,required=True);p.add_argument('--node',required=True);p.add_argument('--report',type=Path,required=True);a=p.parse_args()
 prefix=a.prefix.resolve(strict=True);relative='node_modules/@deepseek-ai/dsh-tool-fs-search/lib/index.js';source=prefix/relative;original=source.read_bytes()
 if json.loads((prefix/'node_modules/@deepseek-ai/dsh/package.json').read_text(encoding='utf-8'))['version']!='0.2.3-alpha.2':raise ValueError('requires alpha.2 prefix')
 s=importlib.util.spec_from_file_location('glob_rt',REPO/'runtime/lib/rtbuild.py');rt=importlib.util.module_from_spec(s);s.loader.exec_module(rt)
 port=HERE/'glob-card-source-retention-alpha2.diff';target,hunks=rt.parse_unified_diff(port.read_text(encoding='utf-8'))[0];assert target==relative
 # Independent candidate must uniquely apply before ordered neighbors are considered.
 standalone=rt.apply_hunks(original.decode(),hunks,port.name)
 text=original.decode();applied=[]
 for name in ('zzzzzzz-grep-retention-preview.diff','glob-card-source-retention.diff','search-card-byte-budget.diff'):
  patch=port if name=='glob-card-source-retention.diff' else REPO/'runtime/patches'/name
  for target,hs in rt.parse_unified_diff(patch.read_text(encoding='utf-8')):
   if target==relative:text=rt.apply_hunks(text,hs,name)
  applied.append(name)
 with tempfile.TemporaryDirectory(prefix='alpha2-glob-') as d:
  module=Path(d)/'search.mjs';module.write_text(text,encoding='utf-8',newline='\n')
  env=dict(os.environ,DSH_PREFIX=str(prefix),SEARCH_MODULE=str(module))
  syntax=subprocess.run([a.node,'--check',str(module)],capture_output=True,text=True)
  tests=subprocess.run([a.node,'--test','--test-reporter=tap',str(HERE/'glob-card-source-retention-alpha2.test.mjs'),str(HERE/'search-card-byte-budget-alpha2.test.mjs')],env=env,capture_output=True,text=True)
 unchanged=source.read_bytes()==original;passed=unchanged and syntax.returncode==tests.returncode==0
 result={'schema':1,'passed':passed,'prefixUnchanged':unchanged,'independentApplies':True,'applied':applied,'patchSha256':hashlib.sha256(port.read_bytes()).hexdigest(),'beforeSha256':hashlib.sha256(original).hexdigest(),'standaloneAfterSha256':hashlib.sha256(standalone.encode()).hexdigest(),'chainAfterSha256':hashlib.sha256(text.encode()).hexdigest(),'syntaxExitCode':syntax.returncode,'tests':{'exitCode':tests.returncode,'output':tests.stdout,'stderr':tests.stderr}}
 a.report.write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8');print(json.dumps({k:result[k] for k in ('passed','prefixUnchanged','independentApplies','applied')}));return 0 if passed else 1
if __name__=='__main__':raise SystemExit(main())

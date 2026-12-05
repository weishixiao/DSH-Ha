#!/usr/bin/env python3
"""Validate alpha.2 input recovery and the upstream durable prompt receipt replacement."""
import argparse,hashlib,importlib.util,json,os,subprocess,tempfile
from pathlib import Path
HERE=Path(__file__).resolve().parent
REPO=HERE.parents[3]
def main():
 p=argparse.ArgumentParser();p.add_argument('--prefix',type=Path,required=True);p.add_argument('--node',required=True);p.add_argument('--report',type=Path,required=True);a=p.parse_args()
 prefix=a.prefix.resolve(strict=True)
 if json.loads((prefix/'node_modules/@deepseek-ai/dsh/package.json').read_text(encoding='utf-8'))['version']!='0.2.3-alpha.2':raise ValueError('requires alpha.2')
 s=importlib.util.spec_from_file_location('input_rt',REPO/'runtime/lib/rtbuild.py');rt=importlib.util.module_from_spec(s);s.loader.exec_module(rt)
 rel='node_modules/@deepseek-ai/dsh-agent-loop/lib/index.js';source=prefix/rel;original=source.read_bytes();patch=HERE/'zzzzzzz-input-recovery-alpha2.diff'
 parsed=rt.parse_unified_diff(patch.read_text(encoding='utf-8'))
 if len(parsed)!=1 or parsed[0][0]!=rel:raise ValueError('input port must only modify agent-loop')
 candidate=rt.apply_hunks(original.decode('utf-8'),parsed[0][1],patch.name)
 controller=prefix/'node_modules/@deepseek-ai/dsh-api-session-controller/lib/index.js';controller_raw=controller.read_bytes()
 # Old controller hunk is replaced by alpha.2's durable receipt implementation, not discarded silently.
 if b'hasPromptRequest(session, requestId)' not in controller_raw or b'promptReceipts' not in controller_raw:raise ValueError('upstream receipt seam changed')
 with tempfile.TemporaryDirectory(prefix='alpha2-input-') as d:
  path=Path(d)/'agent-loop.mjs';path.write_text(candidate,encoding='utf-8',newline='\n')
  syntax=subprocess.run([a.node,'--check',str(path)],capture_output=True,text=True)
  env=dict(os.environ,DSH_PREFIX=str(prefix),INPUT_RECOVERY_MODULE=str(path))
  tests=subprocess.run([a.node,'--test','--test-reporter=tap',str(HERE/'input-recovery-alpha2.test.mjs')],env=env,capture_output=True,text=True)
 unchanged=source.read_bytes()==original and controller.read_bytes()==controller_raw
 passed=unchanged and syntax.returncode==tests.returncode==0
 report={'schema':1,'passed':passed,'prefixUnchanged':unchanged,'patchSha256':hashlib.sha256(patch.read_bytes()).hexdigest(),'beforeSha256':hashlib.sha256(original).hexdigest(),'afterSha256':hashlib.sha256(candidate.encode()).hexdigest(),'controller':{'modified':False,'sha256':hashlib.sha256(controller_raw).hexdigest(),'reason':'alpha.2 hasPromptRequest uses incremental durable inbox insertion and user-message receipts, covering claimed and removed messages plus retry identities, excluding inherited events; do not replace with the old snapshot/inbox scan','verifiedBy':['upstream durable receipt recognizes removed/claimed input with no inbox scan and no repeat history read','upstream receipt preserves retry identity and excludes inherited prefix receipts']},'syntaxExitCode':syntax.returncode,'tests':{'exitCode':tests.returncode,'output':tests.stdout,'stderr':tests.stderr}}
 a.report.write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8');print(json.dumps({'passed':passed,'prefixUnchanged':unchanged,'controllerModified':False,'tests':tests.returncode}));return 0 if passed else 1
if __name__=='__main__':raise SystemExit(main())

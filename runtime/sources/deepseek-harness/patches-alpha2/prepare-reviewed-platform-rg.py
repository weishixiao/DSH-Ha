#!/usr/bin/env python3
"""Prepare a NEW independent acceptance prefix with its lock-pinned ripgrep platform package.
Never writes source/lock, runs installation scripts or executes rg. Only Node resolves the real wrapper.
"""
import argparse,base64,hashlib,io,json,os,re,shutil,stat,subprocess,tarfile,urllib.parse,urllib.request
from pathlib import Path,PurePosixPath


def digest(data):return hashlib.sha256(data).hexdigest()

def fingerprint(root):
 rows={}
 for p in sorted(root.rglob('*')):
  info=p.lstat()
  if getattr(p,'is_junction',lambda:False)():raise ValueError('Unexpected source junction: '+str(p))
  if stat.S_ISLNK(info.st_mode):
   if '/node_modules/.bin/' in '/'+p.relative_to(root).as_posix():continue
   raise ValueError('Unexpected source symlink: '+str(p))
  if stat.S_ISDIR(info.st_mode):continue
  if not stat.S_ISREG(info.st_mode)or info.st_nlink!=1:raise ValueError('Nonregular or hardlinked input: '+str(p))
  rows[p.relative_to(root).as_posix()]=digest(p.read_bytes())
 return digest(json.dumps(rows,sort_keys=True).encode()),rows

def environment():return{k:v for k,v in os.environ.items()if k.upper()in{'PATH','PATHEXT','SYSTEMROOT','WINDIR','COMSPEC','TEMP','TMP','LANG','LC_ALL'}}

def run_node(node,source,cwd):
 p=subprocess.run([str(node),'--input-type=module','-'],input=source,capture_output=True,text=True,encoding='utf-8',env=environment(),cwd=cwd,timeout=30)
 if p.returncode:raise ValueError('Node resolver failed: '+p.stderr)
 return json.loads(p.stdout)

def select(lock,platform,arch):
 name='@vscode/ripgrep-'+platform+'-'+arch
 rows=lock.get('packages',{});wrapper=rows.get('node_modules/@vscode/ripgrep');package=rows.get('node_modules/'+name)
 if not wrapper or not package or wrapper.get('optionalDependencies',{}).get(name)!=package.get('version'):raise ValueError('Platform package not exactly locked by wrapper')
 if platform not in package.get('os',[])or arch not in package.get('cpu',[]):raise ValueError('Platform/CPU mismatch')
 for pkg,row in[('@vscode/ripgrep',wrapper),(name,package)]:
  url=urllib.parse.urlparse(row.get('resolved',''))
  if url.scheme!='https'or url.netloc!='registry.npmjs.org'or not url.path.startswith('/'+pkg+'/-/')or url.query or url.fragment:raise ValueError('Unexpected locked registry URL')
  if not re.fullmatch(r'sha512-[A-Za-z0-9+/]+={0,2}',row.get('integrity','')):raise ValueError('SHA512 integrity required')
 return name,wrapper,package

def verify(data,integrity):
 if 'sha512-'+base64.b64encode(hashlib.sha512(data).digest()).decode()!=integrity:raise ValueError('Archive integrity mismatch')

def archive(row,cache,offline):
 key=hashlib.sha256(row['integrity'].encode()).hexdigest()+'.tgz';path=cache/key
 if path.is_file():data=path.read_bytes()
 else:
  if offline:raise ValueError('Offline archive missing')
  opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
  with opener.open(row['resolved'],timeout=30)as response:data=response.read(32*1024*1024+1)
  if len(data)>32*1024*1024:raise ValueError('Archive too large')
  verify(data,row['integrity']);cache.mkdir(parents=True,exist_ok=True);path.write_bytes(data)
 verify(data,row['integrity']);return data

def members(data):
 files={};total=0
 with tarfile.open(fileobj=io.BytesIO(data),mode='r:gz')as tar:
  for member in tar:
   name=member.name
   if '\\'in name or ':'in name or name.startswith('/')or any(p in('.','..')for p in name.split('/')):raise ValueError('Unsafe archive path')
   path=PurePosixPath(name)
   if not path.parts or path.parts[0]!='package':raise ValueError('Unexpected archive root')
   if member.isdir():continue
   if not member.isfile()or len(path.parts)<2:raise ValueError('Archive link/device/nonregular member')
   relative=PurePosixPath(*path.parts[1:]).as_posix()
   if relative in files:raise ValueError('Duplicate archive member')
   if member.size<0 or member.size>16*1024*1024:raise ValueError('Archive member too large')
   total+=member.size
   if total>32*1024*1024 or len(files)>=100:raise ValueError('Archive limits exceeded')
   files[relative]=tar.extractfile(member).read()
 return files

def checked_package(data,name,version):
 files=members(data)
 meta=json.loads(files['package.json'])
 if meta.get('name')!=name or meta.get('version')!=version:raise ValueError('Archive package identity mismatch')
 return files

def install_files(destination,files):
 if destination.exists():
  actual={p.relative_to(destination).as_posix():p.read_bytes()for p in destination.rglob('*')if p.is_file()}
  if actual!=files:raise ValueError('Existing copied package differs from locked archive: '+str(destination))
  return False
 for rel,data in files.items():
  p=destination/rel;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(data)
  if rel.startswith('bin/')and not rel.endswith('.exe'):p.chmod(0o755)
 return True

def paths_valid(source,out,lock,node,cache,report):
 for p in[source,out,lock,node,cache,report]:
  if not p.is_absolute():raise ValueError('Absolute paths required')
 if out.exists()or out.is_symlink():raise ValueError('Output must be new')
 for p in[out,cache,report]:
  if p.resolve().is_relative_to(source.resolve()):raise ValueError('Output/cache/report must stay outside source')
 if source.resolve().is_relative_to(out.resolve())or cache.resolve().is_relative_to(out.resolve())or out.resolve().is_relative_to(cache.resolve()):raise ValueError('Overlapping copy/cache inputs')
 if lock.resolve().is_relative_to(out.resolve())or node.resolve().is_relative_to(out.resolve()):raise ValueError('Input lies in output')
 if report.resolve().is_relative_to(out.resolve())or report.resolve()==lock.resolve()or report.resolve()==node.resolve():raise ValueError('Report overlaps output/input')
 if lock.resolve().is_relative_to(cache.resolve())or node.resolve().is_relative_to(cache.resolve())or report.resolve().is_relative_to(cache.resolve()):raise ValueError('Cache overlaps immutable input/report')

def prepare(source,out,lock,node,cache,report,offline=False):
 paths_valid(source,out,lock,node,cache,report)
 before_hash,before=fingerprint(source);lock_bytes=lock.read_bytes()
 if(source/'package-lock.json').read_bytes()!=lock_bytes:raise ValueError('Selected lock differs from source lock')
 doc={'schema':1,'source':str(source),'out':str(out),'passed':False,'sourceBeforeSha256':before_hash,'lockSha256':digest(lock_bytes),'scriptSha256':digest(Path(__file__).read_bytes())}
 try:
  identity=run_node(node,"console.log(JSON.stringify({platform:process.platform,arch:process.arch,node:process.version}));",source)
  name,wrapper,package=select(json.loads(lock_bytes),identity['platform'],identity['arch']);doc['identity']=identity
  archives=[]
  for pkg,row in[('@vscode/ripgrep',wrapper),(name,package)]:
   data=archive(row,cache,offline);files=checked_package(data,pkg,row['version']);archives.append((pkg,row,data,files))
  shutil.copytree(source,out,ignore=shutil.ignore_patterns('.bin'))
  doc['packages']=[]
  for pkg,row,data,files in archives:
   added=install_files(out/'node_modules'/pkg,files);doc['packages'].append({'name':pkg,'version':row['version'],'resolved':row['resolved'],'integrity':row['integrity'],'archiveSha256':digest(data),'added':added,'files':{r:digest(b)for r,b in files.items()}})
  script="import{createRequire}from'node:module';import{pathToFileURL}from'node:url';const req=createRequire("+json.dumps(str(out/'package.json'))+");const mod=await import(pathToFileURL(req.resolve('@vscode/ripgrep')).href);console.log(JSON.stringify({rgPath:mod.rgPath}));"
  resolved=Path(run_node(node,script,out)['rgPath']).resolve(strict=True);binary='rg.exe'if identity['platform']=='win32'else'rg';expected=(out/'node_modules'/name/'bin'/binary).resolve(strict=True)
  if resolved!=expected or not resolved.is_file()or resolved.is_symlink():raise ValueError('Real wrapper resolved outside exact platform package')
  expected_bytes=archives[1][3]['bin/'+binary]
  if resolved.read_bytes()!=expected_bytes:raise ValueError('Resolved binary bytes differ from archive')
  for rel in['package.json','package-lock.json']:
   if(source/rel).read_bytes()!=(out/rel).read_bytes():raise ValueError('Copied lock/package input changed')
  doc.update(resolvedRgPath=str(resolved),resolvedBinSha256=digest(expected_bytes),outSha256=fingerprint(out)[0])
 except(Exception,SystemExit)as error:doc['error']=str(error)
 finally:
  after_hash,after=fingerprint(source);doc.update(sourceAfterSha256=after_hash,sourceUnchanged=before==after,lockUnchanged=lock.read_bytes()==lock_bytes)
 doc['passed']=not doc.get('error')and doc['sourceUnchanged']and doc['lockUnchanged']
 report.parent.mkdir(parents=True,exist_ok=True);report.write_text(json.dumps(doc,indent=2)+'\n',encoding='utf-8');return doc

def absolute(value):
 p=Path(value)
 if not p.is_absolute():raise argparse.ArgumentTypeError('Absolute paths required')
 return p

def main(argv=None):
 p=argparse.ArgumentParser(description=__doc__)
 for key in['source','out','lock','node','cache','report']:p.add_argument('--'+key,type=absolute,required=True)
 p.add_argument('--offline',action='store_true');a=p.parse_args(argv)
 try:doc=prepare(a.source.resolve(strict=True),a.out.resolve(),a.lock.resolve(strict=True),a.node.resolve(strict=True),a.cache.resolve(),a.report.resolve(),a.offline)
 except(Exception,SystemExit)as error:p.error(str(error))
 print(json.dumps({'passed':doc['passed'],'out':str(a.out),'report':str(a.report)}));return 0 if doc['passed']else 1
if __name__=='__main__':raise SystemExit(main())

"""Offline workflow checks. Run from repo root with PyYAML and Bash."""
import sys, yaml, subprocess as sp, os, pathlib, tempfile, json, io
from unittest.mock import patch
P=pathlib.Path
jobs=yaml.safe_load(P('.github/workflows/ios-native-experimental.yml').read_text(encoding='utf8'))['jobs']
steps=yaml.safe_load(P('.github/actions/ios-game/action.yml').read_text(encoding='utf8'))['runs']['steps']
for name in ['scene-startup','build']:
 assert jobs[name]['steps']==jobs[name+'-retry']['steps']
 gate=jobs[name+'-capacity']['steps'][0]['run']
 for reason,started,status,want in [('The job was not acquired by Runner of type hosted even after multiple attempts',None,'cancelled',True),('compile error',[1],'failure',False),('user cancelled',None,'cancelled',False),('job was not acquired by Runner of type hosted',[1],'failure',False),('job was not acquired by Runner of type hosted',[],'success',False)]:
  with tempfile.TemporaryDirectory() as t:
   out=P(t)/'out'
   responses=[{'jobs':[dict(name=name,id=1,steps=started,conclusion=status)]},[{'message':reason}]]
   with patch.dict(os.environ,dict(GITHUB_OUTPUT=str(out),GH_TOKEN='mock',TARGET=name,GITHUB_API_URL='https://example.invalid',GITHUB_REPOSITORY='test/test',GITHUB_RUN_ID='1',GITHUB_RUN_ATTEMPT='2')),patch('urllib.request.urlopen',side_effect=lambda *args,**kw:io.StringIO(json.dumps(responses.pop(0)))):
    exec(gate,{})
   assert (out.exists() and out.read_text().strip()=='retry=true')==want
print('PASS 10 capacity decisions')
sh=sys.argv[1] if len(sys.argv)>1 else 'bash'
for step in steps+jobs['scene-startup']['steps']+jobs['build']['steps']:
 if 'run' in step: sp.run([sh,'-n','-c',step['run']],check=True)
print('PASS shell syntax and shared retry steps')
with tempfile.TemporaryDirectory() as t:
 root=P(t)
 env=dict(os.environ,RUNNER_TEMP='.')
 for g in ['pikmin2','pikmin1']:
  (root/'ios-build.log').write_text(g)
  if g=='pikmin1':(root/'Nectar-pikmin1-unsigned.ipa').write_text('mock')
  sp.run([sh,'-ec',steps[-2]['run']],cwd=t,env=dict(env,GAME=g),check=True)
  dest=root/('nectar-results-'+g)
  assert (dest/'ios-build.log').read_text()==g
  assert len(list(dest.glob('*.ipa')))==int(g=='pikmin1')
 for p1,p2,ok in [('success','success',True),('failure','success',False),('success','failure',False),('skipped','skipped',False),('skipped','success',True),('success','skipped',True)]:
  cmd=jobs['build']['steps'][-1]['run'].split('\n',1)[1]
  assert (sp.run([sh,'-ec',cmd],cwd=t,env=dict(env,P1=p1,P2=p2)).returncode==0)==ok
print('PASS isolated mock outputs and six result combinations')

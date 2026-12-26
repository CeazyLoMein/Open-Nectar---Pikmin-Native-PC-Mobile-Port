"""Offline workflow checks. Run from repo root with PyYAML and Bash."""
import sys, yaml, subprocess as sp, os, pathlib, tempfile
from unittest.mock import patch

P = pathlib.Path
jobs = yaml.safe_load(P('.github/workflows/ios-native-experimental.yml').read_text(encoding='utf8'))['jobs']
steps = yaml.safe_load(P('.github/actions/ios-game/action.yml').read_text(encoding='utf8'))['runs']['steps']
observer = yaml.safe_load(P('.github/workflows/ios-capacity.yml').read_text(encoding='utf8'))
watcher = observer['jobs']['check-assignment']
assert 'needs' not in watcher and len(watcher['steps']) == 1
assert 'uses' not in watcher['steps'][0] and watcher['steps'][0]['shell'] == 'python'
assert jobs['build']['needs'] == 'scene-startup'
assert set(jobs) == {'scene-startup', 'build'}
sha = 'b'*40
scope = {'__name__':'test'}
with patch.dict(os.environ, TARGET_SHA=sha, GITHUB_API_URL='https://example.invalid', GITHUB_REPOSITORY='test/test'):
    exec(watcher['steps'][0]['run'], scope)
run = dict(id=123, run_attempt=1, status='completed', conclusion='failure', head_sha=sha,
           head_branch='ios-experimental', event='push', path='.github/workflows/ios-native-experimental.yml', html_url='mock')
job = dict(id=789, run_id=123, run_attempt=1, name='build', head_sha=sha, conclusion='cancelled',
           labels=['xcode-27'], runner_id=0, runner_name='', steps=[])
note = 'The job was not acquired by Runner of type hosted even after multiple attempts'
scope['request'] = lambda path: [{'message':note}]
assert scope['eligible'](run, [job])
assert scope['eligible'](run, [dict(job, name='scene-startup', labels=['macos-26'])])
for change in [dict(steps=[1]), dict(runner_id=3), dict(runner_name='Mac'), dict(conclusion='success'),
               dict(head_sha='c'*40), dict(run_attempt=2), dict(run_id=345), dict(name='unrelated'), dict(labels=['ubuntu-latest'])]:
    assert not scope['eligible'](run, [dict(job, **change)])
assert not scope['eligible'](dict(run, conclusion='cancelled'), [job])
assert not scope['eligible'](run, [job, dict(job, name='compile', steps=[1])])
scope['request'] = lambda path: [{'message':'Manually cancelled'}]
assert not scope['eligible'](run, [job])

def simulate(mode):
    writes = []
    path = '/actions/runs/123'
    def request(endpoint, method='GET'):
        attempt = len(writes)+1
        if method == 'POST':
            assert endpoint == path+'/rerun-failed-jobs'
            writes.append(attempt)
            return
        if endpoint.startswith('/actions/workflows/'):
            assert 'head_sha='+sha in endpoint
            return {'workflow_runs':[run]}
        if endpoint == path:
            return dict(run,run_attempt=attempt)
        if endpoint == path+f'/attempts/{attempt}/jobs':
            return {'jobs':[dict(job,run_attempt=attempt,runner_id=11 if mode=='assigned' and writes else 0)]}
        if endpoint == '/check-runs/789/annotations':
            return [{'message':note}]
        assert endpoint == '/git/ref/heads/ios-experimental'
        return {'object':{'sha':'other' if mode=='superseded' else sha}}
    scope['request'] = request
    with patch.dict(os.environ,GITHUB_SHA=sha),patch('time.sleep') as sleep:
        try:
            scope['watch']()
        except RuntimeError as exc:
            assert mode=='limit' and 'two automatic retries' in str(exc)
        assert len(writes)=={'limit':2,'assigned':1,'superseded':0}[mode]
        assert sleep.call_count <= 2

for mode in ('limit','assigned','superseded'):
    simulate(mode)
print('PASS independent capacity observer, failure filtering, retry limit and newer push')
sh=sys.argv[1] if len(sys.argv)>1 else 'bash'
for step in steps+jobs['scene-startup']['steps']+jobs['build']['steps']:
 if 'run' in step: sp.run([sh,'-n','-c',step['run']],check=True)
print('PASS shell syntax and separate capacity observer')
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
 solo='Nectar-pikmin1-solo-test-unsigned.ipa'
 (root/solo).write_text('mock')
 sp.run([sh,'-ec',steps[-2]['run']],cwd=t,env=dict(env,GAME='pikmin1',IOS_VARIANT='solo-test'),check=True)
 assert (root/'nectar-results-pikmin1'/solo).is_file()
 for p1,p2,ok in [('success','success',True),('failure','success',False),('success','failure',False),('skipped','skipped',False),('skipped','success',True),('success','skipped',True)]:
  cmd=jobs['build']['steps'][-1]['run'].split('\n',1)[1]
  assert (sp.run([sh,'-ec',cmd],cwd=t,env=dict(env,P1=p1,P2=p2)).returncode==0)==ok
print('PASS isolated mock outputs and six result combinations')

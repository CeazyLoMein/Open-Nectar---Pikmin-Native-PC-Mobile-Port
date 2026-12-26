"""Run the repository's iOS Bash steps on Codemagic, with no publishing or signing.

Only the conditions and outputs used in the two pinned workflow files are
supported. Fail closed when a new action or expression needs an adapter.
"""
import argparse
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

import yaml

ROOT = Path(__file__).resolve().parents[1]
GAMES = ('pikmin2', 'pikmin1')
CHECKS = {
    'ROOM_CHECK_OUTCOME': 'coop_room_checks',
    'SOCKET_CHECK_OUTCOME': 'coop_socket_run',
    'PRACTICE_CHECK_OUTCOME': 'coop_practice_checks',
}


def steps_for(target):
    if target == 'scene':
        path = ROOT / '.github/workflows/ios-native-experimental.yml'
        steps = yaml.safe_load(path.read_text(encoding='utf-8'))['jobs']['scene-startup']['steps']
    else:
        if target not in GAMES:
            raise ValueError(target)
        path = ROOT / '.github/actions/ios-game/action.yml'
        steps = yaml.safe_load(path.read_text(encoding='utf-8'))['runs']['steps']

    # Codemagic provides the checkout, cache and artifact collector itself.
    conditions = {
        None: True, 'always()': True, 'success()': True,
        "env.GAME == 'pikmin1'": target == 'pikmin1',
        "env.GAME == 'pikmin2'": target == 'pikmin2',
        "${{ !cancelled() && env.GAME == 'pikmin1' }}": target == 'pikmin1',
        "${{ !cancelled() && env.GAME == 'pikmin1' && steps.coop_socket_build.outcome == 'success' }}": target == 'pikmin1',
    }
    selected = []
    for step in steps:
        if 'uses' in step:
            if step['uses'] not in {'actions/checkout@v4', 'actions/cache@v4', 'actions/upload-artifact@v4'}:
                raise ValueError(f"Unsupported action {step['uses']}")
            continue
        if step.get('shell', 'bash') != 'bash' or '${{' in step['run']:
            raise ValueError(f"Unsupported script in {step['name']}")
        if not conditions[step.get('if')]:
            continue
        for key, value in step.get('env', {}).items():
            if value != '${{ steps.' + CHECKS[key] + '.outcome }}':
                raise ValueError(f'Unknown outcome binding for {key}')
        selected.append(step)
    return selected


def execute(script, env):
    return subprocess.run(['/bin/bash', '-eo', 'pipefail', '-c', script],
                          env=env, cwd=ROOT).returncode


def run_steps(target, env, log, run=execute):
    # Stop the affected game at the first failed check to conserve minutes.
    # Only the two diagnostic/collection steps may still run on failure.
    passed = set()
    failed = False
    for step in steps_for(target):
        if failed and step.get('if') != 'always()':
            continue
        variables = env.copy()
        for key in step.get('env', {}):
            if CHECKS[key] not in passed:
                raise RuntimeError(f'Missing success for {CHECKS[key]}')
            variables[key] = 'success'
        if step.get('id') == 'coop_socket_run' and 'coop_socket_build' not in passed:
            raise RuntimeError('Missing socket probe build')
        if target == 'pikmin1' and step.get('if') == 'success()' and not set(CHECKS) <= passed:
            raise RuntimeError('Missing P1 package checks')
        name = step['name']
        print(f'\n--- {target} / {name} ---', flush=True)
        code = run(step['run'], variables)
        print(f'{code} {name}', file=log, flush=True)
        if code:
            print(f'FAILED {target} / {name} (exit {code})', flush=True)
            failed = True
        else:
            if 'id' in step:
                passed.add(step['id'])
            passed.update(step.get('env', {}))
    return not failed


def build_one(target, build_number, output):
    dest = output / target
    dest.mkdir(parents=True, exist_ok=False)
    with tempfile.TemporaryDirectory(prefix=f'nectar-{target}-') as temp:
        env = dict(os.environ, GITHUB_WORKSPACE=str(ROOT), RUNNER_TEMP=temp,
                   GITHUB_RUN_NUMBER=str(build_number), GAME=target, IOS_VARIANT='standard',
                   IOS_LIVECONTAINER='ON', SCENE_RUNTIME_MAJOR='27')
        with (dest / 'steps.txt').open('w', encoding='utf-8') as log:
            print(f'Build {build_number}', file=log)
            ok = run_steps(target, env, log)
        if target == 'scene':
            return ok
        results = Path(temp) / f'nectar-results-{target}'
        ipa = results / f'Nectar-{target}-unsigned.ipa'
        if not ipa.is_file() or not ipa.stat().st_size:
            print(f'No validated IPA for {target}', flush=True)
            ok = False
        if results.exists():
            for item in results.iterdir():
                if item.suffix != '.ipa' or (ok and item == ipa):
                    shutil.move(str(item), dest / item.name)
        return ok


def build_selected(targets, number, output, build=build_one):
    results = {}
    for game in targets:
        try:
            results[game] = build(game, number, output)
        except Exception:
            import traceback
            traceback.print_exc()
            results[game] = False
    for game, ok in results.items():
        print(game, 'PASS' if ok else 'FAIL', flush=True)
    return bool(results) and all(results.values())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stage', choices=['check', 'scene', 'build'])
    parser.add_argument('games', nargs='?', choices=['both', *GAMES], default='both')
    args = parser.parse_args()
    if args.stage == 'check':
        for target in ('scene', *GAMES):
            print(target, len(steps_for(target)), 'Bash steps')
        return
    project_number = os.environ['PROJECT_BUILD_NUMBER']
    if not re.fullmatch('[1-9][0-9]*', project_number):
        raise ValueError('Expected a positive Codemagic project build number')
    number = 112 + int(project_number)  # Continue from the last GitHub pair.
    targets = GAMES if args.games == 'both' else (args.games,)
    if args.stage == 'scene':
        targets = ('scene',)
    if not build_selected(targets, number, ROOT / 'cm-results'):
        raise SystemExit(1)


if __name__ == '__main__':
    main()

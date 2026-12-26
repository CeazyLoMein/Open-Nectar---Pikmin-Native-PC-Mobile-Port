"""Offline regression checks for the manual Codemagic workflow. Requires PyYAML."""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import codemagic_ios as ci


class CodemagicTest(unittest.TestCase):
    def test_manual_free_workflow(self):
        workflows = yaml.safe_load((ci.ROOT / 'codemagic.yaml').read_text())['workflows']
        self.assertEqual(list(workflows), ['ios-livecontainer'])
        config = workflows['ios-livecontainer']
        self.assertEqual(config['instance_type'], 'mac_mini_m2')
        self.assertEqual(config['environment']['xcode'], '27.1')
        self.assertNotIn('triggering', config)
        self.assertNotIn('publishing', config)
        self.assertEqual(config['inputs']['games']['default'], 'both')
        self.assertEqual(set(config['inputs']['games']['options']), {'both', *ci.GAMES})
        scripts = config['scripts']
        self.assertIn('codemagic_ios.py scene', scripts[-2]['script'])
        self.assertIn('codemagic_ios.py build', scripts[-1]['script'])
        self.assertFalse(any(s.get('ignore_failure') for s in scripts))

    def test_filters_and_failure_gates(self):
        for target in ('scene', *ci.GAMES):
            steps = ci.steps_for(target)
            commands = [s['run'] for s in steps]
            script = '\n'.join(commands)
            self.assertEqual('run_ios_scene_smoke.py' in script, target == 'scene')
            self.assertEqual('run_ios_coop_socket_probe.py --verify' in script, target == 'pikmin1')
            self.assertEqual('pikmin2_native_allocator_test.py' in script, target == 'pikmin2')
            self.assertEqual('zip -qr package.zip' in script, target in ci.GAMES)
            for failure in [None, *range(len(steps))]:
                calls = []

                def fake(cmd, env):
                    index = commands.index(cmd)
                    calls.append(index)
                    for key in steps[index].get('env', {}):
                        self.assertEqual(env[key], 'success')
                    return int(index == failure)

                with self.subTest(target=target, failure=failure), redirect_stdout(StringIO()):
                    ok = ci.run_steps(target, {}, StringIO(), fake)
                    self.assertEqual(ok, failure is None)
                    expected = [i for i, step in enumerate(steps)
                                if failure is None or i <= failure or step.get('if') == 'always()']
                    self.assertEqual(calls, expected)

    def test_independent_outputs_and_missing_package(self):
        for failed in (None, *ci.GAMES, 'both'):
            with self.subTest(failed=failed), tempfile.TemporaryDirectory() as temp:
                output = Path(temp)

                def fake(target, env, log):
                    self.assertEqual(env['IOS_LIVECONTAINER'], 'ON')
                    self.assertEqual(env['IOS_VARIANT'], 'standard')
                    self.assertEqual(env['GITHUB_RUN_NUMBER'], '113')
                    results = Path(env['RUNNER_TEMP']) / f'nectar-results-{target}'
                    results.mkdir()
                    (results / 'ios-build.log').write_text(target)
                    if failed != 'both':
                        (results / f'Nectar-{target}-unsigned.ipa').write_bytes(b'fixture')
                    return target != failed

                with patch.object(ci, 'run_steps', fake), redirect_stdout(StringIO()):
                    ok = ci.build_selected(ci.GAMES, 113, output)
                self.assertEqual(ok, failed is None)
                for game in ci.GAMES:
                    self.assertEqual((output / game / 'ios-build.log').read_text(), game)
                    self.assertEqual((output / game / f'Nectar-{game}-unsigned.ipa').exists(),
                                     failed not in ('both', game))


if __name__ == '__main__':
    unittest.main()

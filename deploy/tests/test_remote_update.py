"""Run the remote updater with mocked Git, publisher and system services."""
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / 'xinlan_update.sh'
BASH = os.environ.get('TEST_BASH') or shutil.which('bash')


@unittest.skipUnless(BASH, 'Bash required')
class RemoteUpdateTest(unittest.TestCase):
    def run_case(self, failure='', mode='merge', legacy=False):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            repo, commands = root / 'repo', root / 'commands'
            app_dir = repo / 'basic_framework-master' if legacy else repo
            deploy = app_dir / 'deploy'
            deploy.mkdir(parents=True)
            (repo / '.git').mkdir()
            commands.mkdir()
            log = root / 'calls'
            (deploy / 'xinlan_frontend_publish.sh').write_text(
                'test "$FRONTEND_DIR" = "$EXPECTED_FRONTEND_DIR" || exit 92\necho publish >> "$CALL_LOG"\n',
                newline='\n',
            )
            scripts = {
                'id': 'if [ "${1:-}" = -u ]; then echo 0; fi',
                'stat': 'echo nodered',
                'flock': 'exit 0',
                'systemctl': 'echo "service $*" >> "$CALL_LOG"',
                'runuser': '''
[ "$1" = -u ] && [ "$2" = nodered ] && [ "$3" = -- ] || exit 90
shift 3
export AS_GIT_OWNER=nodered
exec "$@"
''',
                'git': '''
[ "${AS_GIT_OWNER:-}" = nodered ] || exit 91
echo "git $*" >> "$CALL_LOG"
case " $* " in
  *" diff "*) [ "${FAILURE:-}" != dirty ] || exit 1;;
  *" fetch "*) [ "${FAILURE:-}" != fetch ] || exit 1;;
  *" merge "*) [ "${FAILURE:-}" != merge ] || exit 1;;
esac
exit 0
''',
            }
            for name, body in scripts.items():
                path = commands / name
                path.write_text('#!/usr/bin/env bash\n' + body + '\n', newline='\n')
                path.chmod(0o755)
            source = SCRIPT.read_text(encoding='utf-8')
            source = source.replace('/etc/xinlan-deploy.conf', (root / 'unused-config').as_posix())
            source = source.replace('/var/lock/xinlan-update.lock', (root / 'update.lock').as_posix())
            script = root / 'update.sh'
            script.write_text(source, encoding='utf-8', newline='\n')
            env = os.environ.copy()
            env.update(REPO=repo.as_posix(), CALL_LOG=log.as_posix(), FAILURE=failure,
                       EXPECTED_FRONTEND_DIR=(app_dir / 'frontend').as_posix(),
                       GIT_MERGE_MODE=mode, RESTART_BACKEND='1')
            env.pop('XINLAN_GIT_USER', None)
            prefix = shlex.quote(commands.as_posix())
            if os.name == 'nt':
                prefix = '"$(cygpath -u ' + prefix + ')"'
            command = 'export PATH=' + prefix + ':"$PATH"; bash ' + shlex.quote(script.as_posix())
            result = subprocess.run([BASH, '-c', command], env=env, capture_output=True,
                                    encoding='utf-8', errors='replace')
            calls = log.read_text() if log.exists() else ''
            self.assertEqual(result.returncode == 0, not failure, result.stdout + result.stderr)
            self.assertEqual('publish' in calls, not failure, calls)
            self.assertEqual('service restart' in calls, not failure, calls)
            if not failure:
                self.assertIn('--no-ff --no-edit' if mode == 'merge' else '--ff-only', calls)
                self.assertIn('git log -1 --oneline', calls)

    def test_git_as_repository_owner_and_publish(self):
        self.run_case()

    def test_fast_forward_mode(self):
        self.run_case(mode='ff-only')

    def test_legacy_branch_layout(self):
        self.run_case(legacy=True)

    def test_dirty_checkout_blocks_publish(self):
        self.run_case('dirty')

    def test_fetch_failure_blocks_publish(self):
        self.run_case('fetch')

    def test_merge_conflict_blocks_publish(self):
        self.run_case('merge')


if __name__ == '__main__':
    unittest.main()

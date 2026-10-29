"""Isolated publisher checks; no real nginx/systemd or application DB is used."""
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / 'xinlan_frontend_publish.sh'
BASH = os.environ.get('TEST_BASH') or shutil.which('bash')


@unittest.skipUnless(BASH, 'Bash required')
class PublishTest(unittest.TestCase):
    def run_case(self, failure='', symlink=False):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            frontend, web, commands = [root / name for name in ('frontend', 'web', 'bin')]
            for path in (frontend, web, commands):
                path.mkdir()
            (frontend / 'package.json').write_text('{}')
            (frontend / 'pnpm-lock.yaml').write_text('lockfileVersion: 9')
            (frontend / '.env.production').write_text('KEEP_SERVER_CONFIG=yes\n')
            (web / 'index.html').write_text('OLD ENTRY')
            (web / 'old.js').write_text('OLD RESOURCE')
            live = web
            if symlink:
                live = root / 'live'
                try:
                    live.symlink_to(web, target_is_directory=True)
                except OSError:
                    self.skipTest('Creating symlinks requires OS permission')
            mocks = {
                'id': 'echo 0',
                # Lock semantics are checked by flock itself on the Linux server.
                'flock': 'exit 0',
                'nginx': 'exit 0',
                'systemctl': '[ "${FAILURE:-}" != reload ]',
                'node': 'echo v18.20.8',
                'python3': 'exec ' + shlex.quote(sys.executable.replace('\\', '/')) + ' "$@"',
                'pnpm': '''
if [ "$1" = --version ]; then echo 10.28.2; exit; fi
if [ "$1" = install ]; then exit 0; fi
[ "${FAILURE:-}" != build ] || exit 7
while [ "$1" != --outDir ]; do shift; done
out=$2
mkdir -p "$out/js" "$out/css" "$out/xinlan-v3.3.21"
echo 'NEW JS' > "$out/js/new.js"
echo 'NEW CSS' > "$out/css/new.css"
echo 'BUSINESS' > "$out/xinlan-v3.3.21/index.html"
echo '<script src="/js/new.js"></script><link href="/css/new.css">' > "$out/index.html"
if [ "${FAILURE:-}" = missing ]; then rm "$out/js/new.js"; fi
''',
            }
            for name, body in mocks.items():
                command = commands / name
                command.write_text('#!/usr/bin/env bash\n' + body + '\n', newline='\n')
                command.chmod(0o755)
            # Keep lock files local to the fixture as well.
            script = root / 'publish.sh'
            script.write_text(SCRIPT.read_text(encoding='utf-8').replace(
                '/var/lock/xinlan-frontend-publish.lock',
                (root / 'publish.lock').as_posix()), encoding='utf-8', newline='\n')
            env = os.environ.copy()
            env.update(FRONTEND_DIR=frontend.as_posix(), WEB=live.as_posix(),
                       BACKUP_ROOT=(root / 'backups').as_posix(), FAILURE=failure)
            mock_path = shlex.quote(commands.as_posix())
            if os.name == 'nt':
                mock_path = '"$(cygpath -u ' + mock_path + ')"'
            command = 'export PATH=' + mock_path + ':"$PATH"; bash ' + shlex.quote(script.as_posix())
            result = subprocess.run([BASH, '-c', command], env=env, capture_output=True, text=True, encoding='utf-8', errors='replace')
            output = result.stdout + result.stderr
            self.assertEqual((frontend / '.env.production').read_text(), 'KEEP_SERVER_CONFIG=yes\n')
            self.assertEqual((web / 'old.js').read_text(), 'OLD RESOURCE')
            if failure:
                self.assertNotEqual(result.returncode, 0, output)
                self.assertEqual((web / 'index.html').read_text(), 'OLD ENTRY', output)
            else:
                self.assertEqual(result.returncode, 0, output)
                self.assertIn('/js/new.js', (web / 'index.html').read_text())
                self.assertTrue((web / 'js/new.js').is_file())
            if failure in ('build', 'missing'):
                self.assertFalse((root / 'backups').exists(), output)
            else:
                backups = list((root / 'backups').glob('*/index.html'))
                self.assertEqual(len(backups), 1, output)
                self.assertEqual(backups[0].read_text(), 'OLD ENTRY')

    def test_complete_publish(self):
        self.run_case()

    def test_failed_build_keeps_site(self):
        self.run_case('build')

    def test_missing_asset_keeps_site(self):
        self.run_case('missing')

    def test_reload_failure_restores_entry(self):
        self.run_case('reload')

    def test_symlink_web_root(self):
        self.run_case(symlink=True)


if __name__ == '__main__':
    unittest.main()

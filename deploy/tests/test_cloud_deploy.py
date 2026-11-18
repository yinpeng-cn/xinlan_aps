"""Exercise release switching with mocked build, Git and service commands."""
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / 'xinlan-deploy-cloud.sh'
BASH = os.environ.get('TEST_BASH') or shutil.which('bash')


@unittest.skipUnless(BASH, 'Bash required')
class CloudDeployTest(unittest.TestCase):
    def run_case(self, failure='', legacy=False):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            base, source, commands = [root / name for name in ('base', 'source', 'commands')]
            old = base / 'releases/old'
            app_dir = source / 'basic_framework-master' if legacy else source
            frontend = app_dir / 'frontend'
            for path in (old / 'backend/app/config', old / 'frontend_dist', base / 'bin',
                         base / 'shared', source / '.git', frontend, commands,
                         app_dir / 'backend/app/config',
                         app_dir / 'backend/sql/postgres'):
                path.mkdir(parents=True, exist_ok=True)
            setting = 'quote_plus(self.REDIS_PASSWORD)\n' * 2
            for path in (old / 'backend/app/config/setting.py', app_dir / 'backend/app/config/setting.py'):
                path.write_text(setting)
            (frontend / '.env.production').write_text('KEEP_SERVER_ENV=yes\n')
            (old / 'frontend_dist/index.html').write_text('OLD')
            (app_dir / 'backend/sql/postgres/999_test_schema.sql').write_text('SELECT 1;\n')
            (app_dir / 'backend/main.py').write_text('NEW_MAIN\n')
            pointer = root / 'pointer'
            pointer.write_text(old.as_posix() + '\n')
            scripts = {
                'flock': 'exit 0', 'sleep': 'exit 0',
                'node': 'echo v18.20.8',
                'readlink': 'echo "$OLD_RELEASE"',
                'ln': 'echo "$2" > "$POINTER"',
                'git': '''
case "$3" in
rev-parse) echo abc123;;
log) echo 'abc123 test';;
esac
exit 0
''',
                'python3': 'exec ' + shlex.quote(sys.executable.replace('\\', '/')) + ' "$@"',
                'pnpm': '''
if [ "$1" = --version ]; then echo 10.28.2; exit; fi
if [ "$1" = install ]; then exit 0; fi
[ "${FAILURE:-}" != build ] || exit 7
while [ "$1" != --outDir ]; do shift; done
out=$2
mkdir -p "$out/js" "$out/css" "$out/xinlan-v3.3.21"
echo JS > "$out/js/new.js"
echo CSS > "$out/css/new.css"
echo BUSINESS > "$out/xinlan-v3.3.21/index.html"
echo '<script src="/js/new.js"></script>' > "$out/index.html"
if [ "${FAILURE:-}" = missing ]; then rm "$out/js/new.js"; fi
''',
            }
            for name, body in scripts.items():
                path = commands / name
                path.write_text('#!/usr/bin/env bash\n' + body + '\n', newline='\n')
                path.chmod(0o755)
            (base / 'bin/restart.sh').write_text('''#!/usr/bin/env bash
# A background service must never inherit the publisher lock descriptor.
if (: >&9) 2>/dev/null; then echo 'restart inherited lock FD 9' >&2; exit 42; fi
exit 0
''', newline='\n')
            (base / 'bin/status.sh').write_text('''#!/usr/bin/env bash
if (: >&9) 2>/dev/null; then echo 'status inherited lock FD 9' >&2; exit 42; fi
current=$(cat "$POINTER")
if [ "${FAILURE:-}" = health ] && [ "$current" != "$OLD_RELEASE" ]; then exit 1; fi
echo 'process: running'
echo 'http: 200'
''', newline='\n')
            for path in (base / 'bin').iterdir():
                path.chmod(0o755)
            env = os.environ.copy()
            env.update(XINLAN_BASE=base.as_posix(), XINLAN_SRC=source.as_posix(),
                       OLD_RELEASE=old.as_posix(), POINTER=pointer.as_posix(), FAILURE=failure)
            mock_path = shlex.quote(commands.as_posix())
            if os.name == 'nt':
                mock_path = '"$(cygpath -u ' + mock_path + ')"'
            command = 'export PATH=' + mock_path + ':"$PATH"; bash ' + shlex.quote(SCRIPT.as_posix())
            if legacy:
                command += ' xmy'
            result = subprocess.run([BASH, '-c', command], env=env, capture_output=True,
                                    text=True, encoding='utf-8', errors='replace')
            output = result.stdout + result.stderr
            self.assertEqual((frontend / '.env.production').read_text(), 'KEEP_SERVER_ENV=yes\n')
            self.assertEqual((old / 'frontend_dist/index.html').read_text(), 'OLD')
            releases = list((base / 'releases').iterdir())
            if failure:
                self.assertNotEqual(result.returncode, 0, output)
                self.assertEqual(pointer.read_text().strip(), old.as_posix(), output)
                if failure in ('build', 'missing'):
                    self.assertEqual(len(releases), 1, output)
                else:
                    self.assertIn('已恢复原版本', output)
            else:
                self.assertEqual(result.returncode, 0, output)
                new = next(path for path in releases if path != old)
                self.assertTrue((new / 'frontend_dist/js/new.js').is_file())
                self.assertTrue((new / 'backend/sql/postgres/999_test_schema.sql').is_file())
                self.assertEqual((new / 'backend/main.py').read_text(), 'NEW_MAIN\n')
                self.assertIn('FRONTEND_BUILD=complete', (new / 'DEPLOY_INFO').read_text())
                self.assertNotEqual(pointer.read_text().strip(), old.as_posix())

    def test_success(self):
        self.run_case()

    def test_legacy_branch_layout(self):
        self.run_case(legacy=True)

    def test_build_failure_preserves_current(self):
        self.run_case('build')

    def test_missing_asset_preserves_current(self):
        self.run_case('missing')

    def test_failed_health_restores_current(self):
        self.run_case('health')


if __name__ == '__main__':
    unittest.main()

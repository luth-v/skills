import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import mac_e2e
import transfer
from worker import git

COMMIT = ('-c', 'user.name=Cook', '-c', 'user.email=cook@example.invalid', '-c', 'commit.gpgsign=false')


class MacE2E(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        self.home = Path(tmp.name).resolve()
        for name in ('STATE', 'CONFIG', 'send', 'close'):
            self.addCleanup(setattr, transfer, name, getattr(transfer, name))
        transfer.STATE, transfer.CONFIG = self.home / 'state', self.home / 'config'
        transfer.close = lambda job: None
        transfer.send = self.send
        self.repo = self.home / 'repo'
        self.repo.mkdir()
        os.chdir(self.repo)
        git('init', '-qb', 'main')
        Path('Makefile').write_text('e2e:\n\t@cat result; test ! -e broken\n')
        Path('result').write_text('36 passed (1.0m)\n')
        Path('gone').write_text('old')
        git('add', '.')
        git(*COMMIT, 'commit', '-qm', 'initial')
        transfer.CONFIG.write_text(json.dumps(dict(environmentId='mac',
                                                   checks=dict(projectId='p', repos=[str(self.repo)]))))
        self.mac = self.home / 'mac'
        bin_dir = self.mac / 'bin'
        bin_dir.mkdir(parents=True)
        (bin_dir / 'docker').write_text('#!/bin/sh\nexit 0\n')
        (bin_dir / 'docker').chmod(0o755)
        activate = self.mac / '.local/share/mkr-worker/activate.sh'
        activate.parent.mkdir(parents=True)
        activate.write_text('')
        self.env = dict(os.environ, HOME=str(self.mac), PATH=str(bin_dir) + os.pathsep + os.environ['PATH'])

    def send(self, job, archive):
        shutil.copy(archive, self.home / (job['id'] + '.pyz'))
        return dict(path='upload/runner.pyz', sha='a' * 64)

    def mac_run(self, key):
        jobdir = self.mac / 'jobs' / key
        jobdir.mkdir(parents=True)
        shutil.copy(self.home / (key + '.pyz'), jobdir / 'runner.pyz')
        call = lambda op: subprocess.check_output([sys.executable, str(jobdir / 'runner.pyz'), op],
                                                  env=self.env, text=True)
        self.assertEqual(call('start').strip(), 'STARTED')
        return call('wait')

    def test_run_reports_exit_and_follows_deletions(self):
        first = mac_e2e.prepare(str(self.repo))
        self.assertTrue(first['committed'])
        self.assertEqual(first['delegate']['target']['model'], 'claude-haiku-5-5')
        self.assertTrue(first['delegate']['task'].startswith('!nopii'))
        self.assertNotIn('role', first['delegate'])
        out = self.mac_run(first['id'])
        self.assertIn(f"E2E_RESULT {first['id']} exit=0 tree={first['tree']}", out)
        self.assertIn('36 passed', out)
        work = self.mac / '.local/state/cook/checks/work/repo'
        self.assertTrue((work / 'gone').exists())
        (work / 'node_modules').mkdir()
        mac_e2e.release(first['id'])
        Path('gone').unlink()
        Path('broken').write_text('uncommitted')
        second = mac_e2e.prepare(str(self.repo))
        self.assertFalse(second['committed'])
        out = self.mac_run(second['id'])
        self.assertRegex(out, r'exit=[1-9]')
        self.assertIn('--- log tail', out)
        self.assertFalse((work / 'gone').exists())
        self.assertTrue((work / 'node_modules').exists())

    def test_one_job_at_a_time_and_only_e2e_locks_expire(self):
        first = mac_e2e.prepare(str(self.repo))
        with self.assertRaisesRegex(ValueError, 'busy'):
            mac_e2e.prepare(str(self.repo))
        record = transfer.STATE / (first['id'] + '.json')
        held = json.loads(record.read_text())
        record.write_text(json.dumps(dict(held, started=held['started'] - transfer.STALE_SECONDS - 1)))
        second = mac_e2e.prepare(str(self.repo))
        self.assertEqual((transfer.STATE / 'active').read_text(), second['id'])
        (transfer.STATE / (second['id'] + '.json')).write_text(json.dumps(dict(id=second['id'])))
        with self.assertRaisesRegex(ValueError, 'busy'):
            mac_e2e.prepare(str(self.repo))

    def test_unlisted_repo_stays_local(self):
        transfer.CONFIG.write_text(json.dumps(dict(environmentId='mac', checks=dict(projectId='p', repos=[]))))
        with self.assertRaisesRegex(ValueError, 'no Mac E2E lane'):
            mac_e2e.prepare(str(self.repo))


if __name__ == '__main__':
    unittest.main()

import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import cloud
from worker import git, rev, snapshot

IDENT = ('-c', 'user.name=Cook', '-c', 'user.email=cook@example.invalid', '-c', 'commit.gpgsign=false')
CONFIG = {'scopes': {'own': {'parent': '', 'transport': 'github', 'owner': 'me'},
                     'work': {'parent': '', 'transport': 'bundle', 'claudeConfig': '~/.claude-x'}},
          'antigravityProjects': ['me/app']}


class Cloud(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        self.home = Path(tmp.name).resolve()
        self.config = json.loads(json.dumps(CONFIG))
        self.config['scopes']['own']['parent'] = str(self.home / 'own')
        self.config['scopes']['work']['parent'] = str(self.home / 'work')
        (self.home / 'cloud.json').write_text(json.dumps(self.config))
        for name, value in (('STATE', self.home / 'state'), ('CONFIG', self.home / 'cloud.json')):
            patcher = mock.patch.object(cloud, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def repo(self, scope):
        origin, repo = self.home / (scope + '.git'), self.home / scope / 'app'
        subprocess.run(['git', 'init', '-q', '--bare', '-b', 'main', str(origin)], check=True)
        repo.mkdir(parents=True)
        os.chdir(repo)
        git('init', '-qb', 'main')
        Path('a.txt').write_text('one\n')
        Path('old.txt').write_text('old\n')
        git('add', '.')
        git(*IDENT, 'commit', '-qm', 'secret history')
        Path('a.txt').write_text('two\n')
        git(*IDENT, 'commit', '-qam', 'base')
        git('remote', 'add', 'origin', str(origin))
        git('push', '-q', 'origin', 'main')
        self.work = repo / '.worktrees/task'
        git('worktree', 'add', '-q', '-b', 'task', str(self.work))
        os.chdir(self.work)
        self.plan = self.home / 'plan.md'
        self.plan.write_text(f'# Task\nWORKSPACE: {self.work}\n### Private evidence\n42 rows\n## Claims\nfine\n')
        return origin

    def start(self, scope, stage='implementation', provider='codex', **extra):
        """Everything but the provider's terminal is real."""
        rule = dict(self.config['scopes'][scope], name=scope, slug='me/app' if scope == 'own' else 'app')
        with mock.patch.object(cloud, 'scope_for', return_value=rule), \
                mock.patch.object(cloud, 'launch') as launch, \
                mock.patch.object(cloud, 'launch_folder', side_effect=self.folder), \
                mock.patch.object(cloud.subprocess, 'check_output', return_value=b'true\n'):
            launch.side_effect = extra.pop('error', None)
            return cloud.start({'workspace': str(self.work), 'handoff': str(self.plan), 'base': rev('HEAD'),
                                'stage': stage, 'provider': provider, 'model': 'some-model', 'effort': 'high',
                                'safe': True, 'waitSlot': 0, **extra})

    def folder(self, job, workspace):
        if job['transport'] == 'bundle':
            self.sent = self.real_folder(job, workspace)
            return self.sent
        self.sent = self.home / 'vm'
        subprocess.run(['rm', '-rf', str(self.sent)], check=True)
        subprocess.run(['git', 'clone', '-q', '--depth', '1', 'file://' + str(self.home / 'own.git'), str(self.sent)],
                       check=True)
        return self.sent

    real_folder = staticmethod(cloud.launch_folder)

    def agent(self, key, script, report='### Fixed\n# a heading\nVERDICT: CLEAN\n'):
        """Runs the exact prompt command and scripts, in a private /tmp."""
        vm_tmp = self.home / 'vmtmp'
        vm_tmp.mkdir(exist_ok=True)
        steps = re.search(r'checkout run: `(.*?)`', cloud.prompt_for(cloud.load(key)))[1]
        body = f'set -e\n{steps}\n{script}\nprintf %s "$REPORT" > /tmp/.cook/report.md\nbash /tmp/.cook/finish.sh\n' \
               'if [ -e /tmp/.cook/part.000 ]; then for p in /tmp/.cook/part.*; do ' \
               'bash /tmp/.cook/finish.sh part $((10#${p##*.})); done; fi\n'
        body = body.replace('/tmp', str(vm_tmp))
        # The packaged scripts name /tmp too, so point their copies at the private folder.
        body = body.replace(f'bash {vm_tmp}/.cook/start.sh',
                            f'sed -i "s#/tmp/#{vm_tmp}/#g" {vm_tmp}/.cook/*.sh && bash {vm_tmp}/.cook/start.sh', 1)
        run = subprocess.run(['bash', '-c', body], cwd=self.sent, env=dict(os.environ, REPORT=report),
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.vm = vm_tmp / '.cook'
        return run.stdout

    def test_own_repo_round_trip(self):
        origin = self.repo('own')
        Path('draft.txt').write_text('uncommitted\n')
        key = self.start('own')['id']
        self.agent(key, 'test "$(cat draft.txt)" = uncommitted; test ! -e .cook; echo three > a.txt; rm old.txt; echo n > new.txt')
        plan = (self.vm / 'plan.md').read_text()
        self.assertNotIn('42 rows', plan)
        self.assertNotIn(str(self.home), plan)
        self.assertIn('fine', plan)
        self.assertEqual(cloud.wait(key)['status'], 'done')
        result = cloud.collect(key)
        self.assertEqual(Path('a.txt').read_text(), 'three\n')
        self.assertFalse(Path('old.txt').exists())
        self.assertEqual(Path('new.txt').read_text(), 'n\n')
        self.assertEqual(result['tree'], snapshot())
        self.assertIn('# a heading', Path(result['report']).read_text())
        self.assertEqual(cloud.collect(key)['tree'], cloud.load(key)['tree'])
        self.assertEqual(cloud.clean(key)['keptBranches'], [])
        heads = subprocess.check_output(['git', 'ls-remote', '--heads', str(origin)], text=True)
        self.assertEqual(heads.count('refs/heads/'), 1)

    def test_bundle_has_no_history_and_returns_a_patch(self):
        self.repo('work')
        key = self.start('work', provider='claudeAgent_x')['id']
        log = subprocess.check_output(['git', 'log', '--all', '--format=%s'], cwd=self.sent, text=True)
        self.assertNotIn('secret history', log)
        self.assertEqual(subprocess.check_output(['git', 'remote'], cwd=self.sent), b'')
        out = self.agent(key, 'head -c 60000 /dev/urandom > blob.bin; echo three > a.txt')
        text = '\n'.join('  ' + line for line in out.splitlines())
        job = cloud.load(key)
        job['session'] = 'session_x'
        cloud.save(job)
        with mock.patch.object(cloud, 'events', return_value=text):
            self.assertEqual(cloud.wait(key)['status'], 'done')
        cloud.collect(key)
        self.assertEqual(Path('a.txt').read_text(), 'three\n')
        self.assertEqual(Path('blob.bin').stat().st_size, 60000)
        self.assertTrue(cloud.clean(key)['deleteSession'])
        done = cloud.done_line(job, text)
        broken = text.replace('PART 1\n', 'PART 9\n')
        with self.assertRaisesRegex(ValueError, 'missing'):
            cloud.unpack(broken, done[1], int(done[2]))
        with self.assertRaisesRegex(ValueError, 'checksum'):
            cloud.unpack(text, '0' * 64, int(done[2]))

    def test_reviewer_stays_blind_and_cannot_change_code(self):
        self.repo('own')
        docs = self.home / 'docs'
        docs.mkdir()
        (docs / 'adversarial-review.md').write_text('look')
        with mock.patch.object(cloud, 'HERE', docs):
            key = self.start('own', stage='adversarial')['id']
        self.agent(key, f'test ! -e {self.home}/vmtmp/.cook/plan.md; echo sneaky > a.txt')
        cloud.wait(key)
        with self.assertRaisesRegex(ValueError, 'read-only'):
            cloud.collect(key)
        self.assertEqual(Path('a.txt').read_text(), 'two\n')

    def test_workspace_changes_during_the_run_are_kept(self):
        self.repo('own')
        key = self.start('own')['id']
        self.agent(key, 'echo three > a.txt')
        cloud.wait(key)
        Path('a.txt').write_text('mine\n')
        with self.assertRaisesRegex(ValueError, 'changed since'):
            cloud.collect(key)
        self.assertEqual(Path('a.txt').read_text(), 'mine\n')
        with self.assertRaisesRegex(ValueError, 'not collected'):
            cloud.clean(key)

    def test_failed_launch_and_foreign_branch(self):
        origin = self.repo('own')
        result = self.start('own', error=ValueError('quota'))
        self.assertEqual(result['route'], 'failed')
        self.assertTrue(cloud.load(result['id'])['quota'])
        branch = cloud.load(result['id'])['out']
        git('push', '-q', 'origin', 'HEAD:refs/heads/' + branch)
        self.assertEqual(cloud.clean(result['id'])['keptBranches'], [branch])
        self.assertIn(branch, subprocess.check_output(['git', 'ls-remote', str(origin)], text=True))

    def test_fix_recheck_uses_the_tree_before_the_fix(self):
        self.repo('own')
        Path('a.txt').write_text('built\n')
        fix = self.start('own', stage='fix')['id']
        Path('a.txt').write_text('fixed\n')
        key = self.start('own', stage='checks', fixJob=fix)['id']
        self.assertIn('+fixed', git('diff', cloud.load(key)['fixBase'], cloud.load(key)['input']).decode())

    def test_routes(self):
        for name in ('own', 'work', 'other'):
            (self.home / name / 'app').mkdir(parents=True)
        own, work = self.home / 'own/app', self.home / 'work/app'
        scope = cloud.scope_for(own, 'https://github.com/me/app.git', self.config)
        self.assertEqual(scope['slug'], 'me/app')
        cloud.check_route(scope, 'post_review', 'antigravity', self.config)
        for repo, remote in ((own, 'https://github.com/SomeOrg/app.git'), (own, 'https://github.com.evil/me/app'),
                             (self.home / 'other/app', 'https://github.com/me/app.git')):
            with self.assertRaises(ValueError):
                cloud.scope_for(repo, remote, self.config)
        bundle = cloud.scope_for(work, 'https://github.com/me/app.git', self.config)
        self.assertEqual(bundle['transport'], 'bundle')
        cloud.check_route(bundle, 'fix', 'claude', self.config)
        for stage, family in (('fix', 'codex'), ('post_review', 'claude')):
            with self.assertRaises(ValueError):
                cloud.check_route(bundle, stage, family, self.config)
        with self.assertRaises(ValueError):
            cloud.check_route(dict(scope, slug='me/other'), 'fix', 'antigravity', self.config)

    def test_plan_secrets(self):
        for bad in ('password: hunter22', 'API_KEY=abcdef123', 'ghp_' + 'a' * 36, 'BASE_DIRTY: yes'):
            with self.assertRaises(ValueError):
                cloud.clean_plan(bad, '/w')
        kept = cloud.clean_plan('## A\n### Private evidence\nx\n#### deeper\ny\n### After\nz\nthe token: refreshes\n'.replace(': refreshes', ' refreshes'), '/w')
        self.assertEqual(kept, '## A\n### After\nz\nthe token refreshes\n')

    def test_go_release(self):
        self.repo('own')
        self.assertEqual(cloud.go_release(snapshot()), ('', ''))
        Path('go.mod').write_text('module x\n\ngo 1.26.0\n')
        Path('api').mkdir()
        Path('api/go.mod').write_text('module y\n\ngo 1.27.5\n')
        listing = io.BytesIO(json.dumps([{'version': 'go1.27.5', 'files': [
            {'filename': 'go1.27.5.linux-amd64.tar.gz', 'sha256': 'abc'}]}]).encode())
        with mock.patch.object(cloud.urllib.request, 'urlopen', return_value=listing):
            self.assertEqual(cloud.go_release(snapshot()), ('go1.27.5', 'abc'))
        with mock.patch.object(cloud.urllib.request, 'urlopen', side_effect=OSError):
            self.assertEqual(cloud.go_release(snapshot()), ('', ''))

    def test_quota_words(self):
        for real in ("You've hit your usage limit.", 'You have reached your weekly limit', 'Quota exceeded'):
            self.assertTrue(cloud.QUOTA.search(real), real)
        # Codex shows this in its effort menu on every launch.
        self.assertIsNone(cloud.QUOTA.search('6. More reasoning…   Max and Ultra consume usage limits faster'))

    def test_slots(self):
        now = time.time()
        job = lambda family, end=60: {'family': family, 'status': 'running', 'deadline': now + end}
        limits = {'perProvider': 2, 'total': 3}
        self.assertIsNone(cloud.busy([job('codex')], 'codex', limits, now))
        self.assertIn('codex', cloud.busy([job('codex')] * 2, 'codex', limits, now))
        self.assertIsNone(cloud.busy([job('codex', -1)] * 5, 'codex', limits, now))
        self.assertIn('all', cloud.busy([job('codex'), job('codex'), job('claude')], 'antigravity', limits, now))

    def test_default_after_five_different_runs(self):
        for n in (1, 1, 2, 3, 4):
            state = cloud.record(f'/h/{n}.md')
        self.assertEqual(state, {'auto': 'mac', 'runs': 4, 'needed': 5})
        self.assertEqual(cloud.record('/h/5.md')['auto'], 'cloud')


if __name__ == '__main__':
    unittest.main()

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from urllib.error import HTTPError
from urllib.request import urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import transfer
from worker import git, rev, snapshot, check_files


class Transfer(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        self.home = Path(tmp.name).resolve()
        self.linux, self.mac = self.home / 'linux-repo/.worktrees/linux', self.home / 'mac-scratch'
        repo = self.home / 'linux-repo'
        repo.mkdir()
        os.chdir(repo)
        git('init', '-qb', 'main')
        Path('tracked').write_text('linux')
        Path('delete').write_text('old')
        Path('.gitignore').write_text('ignored\n')
        git('add', '.')
        git('-c','user.name=Cook','-c','user.email=cook@example.invalid',
            '-c','commit.gpgsign=false','commit','-qm','initial')
        git('worktree','add','-q','-b','cook-test',str(self.linux))
        self.mac.mkdir()
        os.chdir(self.linux)
        self.job = dict(id='test',branch='cook-test',workspace=str(self.linux),base=rev('HEAD'))
        self.plan = 'WORKSPACE: ' + str(self.linux)
        old = transfer.CONFIG
        self.addCleanup(setattr,transfer,'CONFIG',old)
        transfer.CONFIG = self.home / 'config'
        transfer.CONFIG.write_text(json.dumps(dict(environmentId='mac', scopes={'amy': {'parent': str(self.home)}})))
        self.app = self.home / 'worker.pyz'

    def worker(self,*args):
        return subprocess.check_output([sys.executable,str(self.app),*args],text=True)

    def test_fix_round_trip(self):
        Path('tracked').write_text('staged')
        git('add','tracked')
        Path('tracked').write_text('unstaged')
        Path('new').write_text('first implementation')
        Path('ignored').write_text('never send')
        original_index = git('write-tree')
        transfer.prepare(self.job,self.plan,'fix')
        transfer.package(self.job,self.plan,self.app)
        os.chdir(self.mac)
        self.worker('start')
        self.assertFalse(Path('ignored').exists())
        self.assertEqual(Path('tracked').read_text(),'unstaged')
        self.assertEqual(Path('new').read_text(),'first implementation')
        Path('delete').unlink()
        Path('new').write_text('fixed')
        Path('binary').write_bytes(b'\0\x01\x02')
        Path('binary').chmod(0o755)
        ready,_,sha,port,token = self.worker('finish').split()
        self.assertEqual(ready,'COOK_READY')
        with self.assertRaises(HTTPError):
            urlopen(f'http://127.0.0.1:{port}/' + '0'*32)
        encoded = urlopen(f'http://127.0.0.1:{port}/{token}').read().decode()
        os.chdir(self.linux)
        with self.assertRaisesRegex(ValueError,'checksum'):
            transfer.apply(self.job,'0'*64,encoded)
        Path('concurrent').touch()
        with self.assertRaisesRegex(ValueError,'Linux changed'):
            transfer.apply(self.job,sha,encoded)
        Path('concurrent').unlink()
        transfer.apply(self.job,sha,encoded)
        self.assertEqual(git('write-tree'),original_index)
        self.assertEqual(Path('new').read_text(),'fixed')
        self.assertEqual(Path('binary').read_bytes(),b'\0\x01\x02')
        self.assertTrue(os.access('binary',os.X_OK))
        self.assertFalse(Path('delete').exists())
        bound = dict(self.job, path='u/worker.pyz', sha='a'*64, result={'sha': sha})
        spec = transfer.launch_spec(bound, 'fix', 'codex', 'gpt-6.3-astra', 'medium')
        self.assertTrue(spec['message'].startswith('!nopii'))
        self.assertTrue(spec['scratch'])
        self.assertTrue(spec['notifyOnCompletion'])
        self.assertNotIn('projectId', spec)
        self.assertEqual(spec['modelSelection']['options']['reasoningEffort'], 'medium')
        claude = transfer.launch_spec(bound, 'fix', 'claudeAgent_amy', 'claude-opus-5-6')['modelSelection']
        self.assertEqual(claude, {'instanceId': 'claudeAgent', 'model': 'claude-opus-5-6', 'options': {'effort': 'medium'}})
        with self.assertRaisesRegex(ValueError, 'provisioned'):
            transfer.launch_spec(bound, 'fix', 'claudeAgent', 'claude-fable-5-2')
        clean = transfer.clean_spec(bound)
        self.assertTrue(clean['message'].startswith('!nopii'))
        self.assertIn(sha, clean['message'])
        os.chdir(self.mac)
        self.worker('clean',sha)
        self.assertEqual(list(self.mac.iterdir()), [])
        self.assertFalse((self.app.parent / 'patch.b64').exists())

    def test_scopes_and_base(self):
        repo = self.home / 'linux-repo'
        config = dict(environmentId='mac', scopes={'slop': {'repo': str(repo)}})
        self.assertEqual(transfer.identify(config)['scope'], 'slop')
        config['scopes']['slop']['repo'] = str(self.home / 'other')
        with self.assertRaisesRegex(ValueError, 'scope'):
            transfer.identify(config)
        config['scopes']['mkr'] = {'parent': str(self.home)}
        self.assertEqual(transfer.identify(config)['scope'], 'mkr')
        base = self.job['base']
        self.assertEqual(transfer.source_ref(base), base)
        git('update-ref', 'refs/remotes/origin/master', base)
        self.assertEqual(transfer.source_ref(base), 'origin/master')
        git('update-ref', 'refs/remotes/origin/develop', base)
        self.assertEqual(transfer.source_ref(base), base)
        git('symbolic-ref', 'refs/remotes/origin/HEAD', 'refs/remotes/origin/develop')
        self.assertEqual(transfer.source_ref(base), 'origin/develop')
        os.chdir(repo)
        with self.assertRaisesRegex(ValueError, 'isolated'):
            transfer.identify(config)

    def test_private_or_dirty(self):
        with self.assertRaises(ValueError):
            transfer.prepare(self.job,self.plan+'\n### Private evidence','implementation')
        Path('untracked').touch()
        with self.assertRaises(ValueError):
            transfer.prepare(self.job,self.plan,'implementation')
        Path('.env').touch()
        with self.assertRaises(ValueError):
            check_files(snapshot())
        Path('.env').unlink()
        Path('ca.pem').write_text('-----BEGIN CERTIFICATE-----\nMIIB\n-----END CERTIFICATE-----\n')
        check_files(snapshot())
        Path('ca.pem').write_text('-----BEGIN PRIVATE KEY-----\nSECRET\n-----END PRIVATE KEY-----\n')
        with self.assertRaises(ValueError):
            check_files(snapshot())
        Path('ca.pem').unlink()
        Path('outside').symlink_to('../elsewhere')
        with self.assertRaises(ValueError):
            check_files(snapshot())

    def test_locked_prototype_bundled(self):
        plan_file = self.home / 'handoff.md'
        proto_dir = self.home / 'handoff'
        proto_dir.mkdir()
        (proto_dir / 'mock.html').write_text('<h1>Locked</h1>')
        (proto_dir / 'screen.png').write_bytes(b'\x89PNG\r\n\x1a\n')
        (proto_dir / '.hidden').write_text('skip')
        plan = f'WORKSPACE: {self.linux}\n\n## Locked prototype\n- {proto_dir}/mock.html\n- {proto_dir}/screen.png\n'
        plan_file.write_text(plan)
        transfer.prepare(self.job, plan, 'implementation', plan_path=plan_file)
        self.assertEqual(self.job['prototypeDir'], str(proto_dir.resolve()))
        transfer.package(self.job, plan, self.app)
        os.chdir(self.mac)
        self.worker('start')
        state = self.app.resolve().parent
        self.assertEqual((state / 'prototype/mock.html').read_text(), '<h1>Locked</h1>')
        self.assertTrue((state / 'prototype/screen.png').is_file())
        self.assertFalse((state / 'prototype/.hidden').exists())
        mac_plan = (state / 'plan.md').read_text()
        self.assertIn(str((state / 'prototype').resolve()) + '/mock.html', mac_plan)
        self.assertNotIn(str(proto_dir.resolve()), mac_plan)


if __name__ == '__main__':
    unittest.main()

"""Local contract tests only: no GitHub run, credentials, network or package."""
import importlib.util
from pathlib import Path
import subprocess
import tempfile
import unittest

spec = importlib.util.spec_from_file_location('private_binding', Path(__file__).with_name('rebirth-private-run-binding.py'))
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class PrivateBinding(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='rebirth-binding-synthetic-')
        self.addCleanup(temp.cleanup)
        self.source, self.controller = (Path(temp.name).resolve() / n for n in ('source', 'controller'))
        self.source_sha, self.source_tree = self.repo(self.source, 'source-placeholder')
        self.controller_sha, self.controller_tree = self.repo(self.controller, module.CONTROLLER_WORKFLOW)
        self.source_ref = 'refs/heads/ci/rebirth-next'
        self.controller_ref = 'refs/heads/ci/retention-next'
        self.env = dict(GITHUB_REPOSITORY=module.CONTROLLER_REPOSITORY, GITHUB_EVENT_NAME='workflow_dispatch',
                        GITHUB_RUN_ATTEMPT='1', GITHUB_RUN_ID='12345', GITHUB_SHA=self.controller_sha,
                        GITHUB_WORKFLOW_SHA=self.controller_sha, GITHUB_REF=self.controller_ref,
                        GITHUB_WORKFLOW_REF=f'{module.CONTROLLER_REPOSITORY}/{module.CONTROLLER_WORKFLOW}@{self.controller_ref}')

    def repo(self, root, path):
        root.mkdir()
        module.git(root, 'init', '--quiet', '--template=')
        target = root/path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b'test-only data\n')
        module.git(root, 'add', '--', path)
        module.git(root, '-c', 'user.name=Test Fixture', '-c', 'user.email=fixture@example.invalid',
                   '-c', 'commit.gpgsign=false', 'commit', '-qm', 'Synthetic test fixture')
        return module.git(root, 'rev-parse', 'HEAD', 'HEAD^{tree}').decode().split()

    def check(self, **overrides):
        args = dict(env=self.env, source=self.source, controller=self.controller, source_ref=self.source_ref,
                    source_sha=self.source_sha, source_tree=self.source_tree, controller_ref=self.controller_ref,
                    controller_tree=self.controller_tree)
        return module.bind(**(args | overrides))

    def test_two_real_checkouts_bound_without_admission(self):
        receipt = self.check()
        self.assertIs(receipt['admission'], False)
        self.assertEqual(receipt['runId'], '12345')
        self.assertEqual(receipt['source']['commit'], self.source_sha)
        self.assertEqual(receipt['controller']['commit'], self.controller_sha)
        self.assertNotIn(str(self.source), str(receipt))

    def test_wrong_transport_fails(self):
        for field, value in (('GITHUB_REPOSITORY', module.SOURCE_REPOSITORY), ('GITHUB_RUN_ATTEMPT', '2'),
                             ('GITHUB_EVENT_NAME', 'push'), ('GITHUB_SHA', self.source_sha),
                             ('GITHUB_WORKFLOW_REF', 'wrong'), ('GITHUB_REF', self.source_ref), ('GITHUB_RUN_ID', '01')):
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, 'PRIVATE_BIND_'):
                self.check(env=self.env | {field: value})

    def test_wrong_sha_tree_and_legacy_ref_fail(self):
        for name in ('source_sha', 'source_tree', 'controller_tree'):
            with self.subTest(field=name), self.assertRaisesRegex(ValueError, 'PRIVATE_BIND_CHECKOUT_ID'):
                self.check(**{name: 'f'*40})
        with self.assertRaisesRegex(ValueError, 'PRIVATE_BIND_DISTINCT_CHECKOUTS'):
            self.check(source=self.controller)
        for ref in ('refs/heads/main', 'refs/heads/sync/rebirth-latest-20261116'):
            with self.subTest(ref=ref), self.assertRaisesRegex(ValueError, 'PRIVATE_BIND_SOURCE_REF'):
                self.check(source_ref=ref)

    def test_tracked_and_untracked_drift_fail(self):
        (self.source/'source-placeholder').write_bytes(b'changed\n')
        with self.assertRaisesRegex(ValueError, 'PRIVATE_BIND_DIRTY_CHECKOUT'):
            self.check()
        (self.source/'source-placeholder').write_bytes(b'test-only data\n')
        (self.controller/'extra').touch()
        with self.assertRaisesRegex(ValueError, 'PRIVATE_BIND_DIRTY_CHECKOUT'):
            self.check()


if __name__ == '__main__':
    unittest.main()

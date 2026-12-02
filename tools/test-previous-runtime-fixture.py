#!/usr/bin/env python3
"""小字节契约仅在测试内注入；不将合成数据宣称为真正 build212 APK。"""
import argparse
from contextlib import ExitStack, redirect_stderr
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
import zlib
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


def load(name, filename):
    spec = importlib.util.spec_from_file_location(name, ROOT / 'tools' / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


fixture = load('previous_fixture_test_contract', 'previous-runtime-fixture.py')
runner = load('previous_fixture_test_runner', 'run-host-tests.py')
child = load('previous_fixture_test_child', 'test-build193-patch-chain.py')


class PreviousRuntimeFixtureTest(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix='previous-runtime-contract-')
        self.addCleanup(self.temporary.cleanup)
        self.directory = Path(self.temporary.name)
        self.good_bytes = b'test-only previous generation fixture\x00\xff\n'
        self.good = self.directory / 'test-only-build212.apk'
        self.good.write_bytes(self.good_bytes)
        # 只在测试内替换摘要；生产入口没有契约参数、环境变量或 CLI override。
        self.small_contract = fixture.CONTRACT._replace(sha256=hashlib.sha256(self.good_bytes).hexdigest())
        environment = patch.dict(os.environ, {}, clear=True)
        environment.start()
        self.addCleanup(environment.stop)
        actual, = (row for row in runner.load_manifest()['tests'] if row['path'] == runner.HISTORY_CASE)
        self.assertEqual((actual['stage'], actual['timeoutSeconds'], actual['args']),
                         ('runtime', 120, ['--jdk', '{jdk}', runner.HISTORY_ARG]))
        self.row = dict(actual, requires=['previous_runtime'], args=[runner.HISTORY_ARG])

    def inputs(self, selected, archive=None):
        args = argparse.Namespace(node='node', toolchain_root=None, playwright=None,
                                  browsers_path=None, jdk=None, mobile_upstream='.',
                                  flavor='standard', previous_runtime_apk=selected, previous_runtime_archive=archive)
        return runner.Inputs(args)

    def values(self, selected, archive=None):
        return self.inputs(selected, archive).values(self.directory, self.row)

    def contracts(self):
        stack = ExitStack()
        for module in (fixture, runner.previous_runtime_fixture, child.previous_runtime_fixture):
            stack.enter_context(patch.object(module, 'CONTRACT', self.small_contract))
        return stack

    def test_production_contract_is_exact_and_shared(self):
        expected = fixture.ApkIdentity(
            212, '0.2.1-rc.3',
            '2a69a315eca22f8711a97122a54a2f8beb4d98e624a04d8bb3afa65a420e89d2',
            'https://github.com/SunsetRNE/DSHA-Sunset-mod/releases/download/'
            'dsha-a-su-build212-20261030-150600/dsha-a-su-eb278988.apk')
        self.assertEqual(fixture.CONTRACT, expected)
        self.assertEqual(runner.previous_runtime_fixture.CONTRACT, expected)
        self.assertEqual(child.previous_runtime_fixture.CONTRACT, expected)
        self.assertEqual(child.OLD_ARCHIVE_SHA,
                         'a02cc5a42727238491ee36d4b0b46461d035dd6f8fca22580eb19d8456fbefc3')
        for verify in (fixture.verify_apk, self.values):
            with self.assertRaisesRegex(ValueError, 'PREVIOUS_RUNTIME_APK_IDENTITY'):
                verify(self.good)
        with self.assertRaisesRegex(ValueError, 'PREVIOUS_RUNTIME_APK_IDENTITY'):
            child.parse_args(['--old-apk', str(self.good)])

    def test_verified_path_passes_runner_and_child_under_test_only_contract(self):
        with self.contracts():
            self.assertEqual(fixture.verify_apk(self.good), self.good.resolve())
            argv = self.values(str(self.good))['previousRuntimeInput']
            self.assertEqual(argv, ('--old-apk', str(self.good.resolve())))
            args = child.parse_args(argv)
            self.assertEqual(args.old_apk, self.good.resolve())
            # 不缓存路径的已验证状态；同一路径字节变化后必须重新拒绝。
            self.good.write_bytes(self.good_bytes + b'changed')
            with self.assertRaisesRegex(ValueError, 'PREVIOUS_RUNTIME_APK_IDENTITY'):
                self.values(str(self.good))
            with self.assertRaisesRegex(ValueError, 'PREVIOUS_RUNTIME_APK_IDENTITY'):
                child.parse_args(argv)

    def test_real_temporary_byte_negative_controls_reject_in_both_consumers(self):
        # 这些是标明 generation 的测试字节，不是假造/下载的历史 APK。
        cases = {
            'wrong': b'wrong fixture bytes',
            'current-build359': b'test-only current generation 0.2.2-rc.1 build359',
            'previous-build192': b'test-only obsolete generation build192',
            '192-digest-as-content': b'f1b332bc087e999bf9bd8954a70c9c7ad869d0a04193933d446854f0e31fbf3c',
        }
        with self.contracts():
            for name, content in cases.items():
                with self.subTest(name=name):
                    selected = self.directory / (name + '.apk')
                    selected.write_bytes(content)
                    with self.assertRaisesRegex(ValueError, 'PREVIOUS_RUNTIME_APK_IDENTITY'):
                        self.values(str(selected))
                    with self.assertRaisesRegex(ValueError, 'PREVIOUS_RUNTIME_APK_IDENTITY'):
                        child.parse_args(['--old-apk', str(selected)])
            missing = self.directory / 'missing.apk'
            for selected in (missing, self.directory):
                with self.subTest(missing=str(selected)):
                    with self.assertRaisesRegex(ValueError, 'PREVIOUS_RUNTIME_APK_MISSING'):
                        self.values(str(selected))
                    with self.assertRaisesRegex(ValueError, 'PREVIOUS_RUNTIME_APK_MISSING'):
                        child.parse_args(['--old-apk', str(selected)])

    def test_absent_argument_fails_closed(self):
        with self.assertRaisesRegex(ValueError, 'HOST_PREVIOUS_RUNTIME_APK_REQUIRED'):
            self.values(None)
        with self.assertRaisesRegex(ValueError, 'PREVIOUS_RUNTIME_APK_REQUIRED'):
            fixture.verify_apk(None)
        with patch.dict(os.environ, {}, clear=True), redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as error:
                child.parse_args([])
        self.assertEqual(error.exception.code, 2)

    def test_archive_remains_independently_hash_pinned(self):
        self.assertEqual(runner.previous_runtime_fixture.ARCHIVE_BYTES, 127_671_447)
        self.assertEqual(runner.previous_runtime_fixture.ARCHIVE_SHA256, child.OLD_ARCHIVE_SHA)
        wrong = self.directory / 'wrong-runtime.tar'
        wrong.write_bytes(b'test-only wrong archive')
        with self.assertRaisesRegex(ValueError, 'PREVIOUS_RUNTIME_ARCHIVE_SIZE'):
            self.values(None, wrong)
        with self.assertRaisesRegex(AssertionError, 'OLD_212_ARCHIVE_IDENTITY'):
            child.parse_args(['--old-archive', str(wrong)])

    def test_archive_routes_one_exact_argument_pair_and_rechecks_bytes(self):
        archive = self.directory / 'test-only-runtime.tar'
        content = b'test-only runtime bytes'
        archive.write_bytes(content)
        digest = hashlib.sha256(content).hexdigest()
        inputs = self.inputs(None, archive)
        with patch.multiple(runner.previous_runtime_fixture, ARCHIVE_BYTES=len(content), ARCHIVE_SHA256=digest), \
                patch.object(child, 'OLD_ARCHIVE_SHA', digest), \
                patch.object(runner.previous_runtime_report, 'verify', return_value={'status': 'PASS'}) as receipt, \
                patch.object(runner.subprocess, 'run', return_value=argparse.Namespace(returncode=0)) as run:
            item = runner.run_one(inputs, self.row, self.directory)
            self.assertEqual(item['status'], 'PASS', item)
            self.assertEqual(item['previousRuntimeArchiveRecheck'], 'PASS')
            self.assertEqual(item['previousRuntimeReport'], {'status': 'PASS'})
            receipt.assert_called_once()
            argv = run.call_args.args[0][3:]
            self.assertEqual(argv, ['--old-archive', str(archive.resolve())])
            self.assertEqual(run.call_args.kwargs['timeout'], 120)
            parsed = child.parse_args(argv)
            self.assertEqual(parsed.old_archive, archive.resolve())
            self.assertIsNone(parsed.old_apk)
            archive.write_bytes(b'X'+content[1:])
            with self.assertRaisesRegex(ValueError, 'PREVIOUS_RUNTIME_ARCHIVE_IDENTITY'):
                self.values(None, archive)
            with self.assertRaisesRegex(AssertionError, 'OLD_212_ARCHIVE_IDENTITY'):
                child.parse_args(argv)
        with self.assertRaisesRegex(ValueError, 'PREVIOUS_RUNTIME_ARCHIVE_MISSING'):
            self.values(None, self.directory / 'missing.tar')
        with self.assertRaisesRegex(ValueError, 'HOST_PREVIOUS_RUNTIME_INPUT_CONFLICT'):
            self.values(self.good, archive)

    def test_archive_recheck_invalidates_pass_without_masking_failure_or_timeout(self):
        archive = self.directory / 'test-only-archive.tar'
        content = b'test-only pinned archive'
        inputs = self.inputs(None, archive)
        for exit_code, expected in ((0, 'FAILED_FIXTURE_INVALIDATED'), (7, 'FAILED'), (None, 'TIMEOUT')):
            with self.subTest(exit_code=exit_code):
                archive.write_bytes(content)

                def child_result(*args, **kwargs):
                    archive.write_bytes(b'X' + content[1:])
                    if exit_code is None:
                        raise runner.subprocess.TimeoutExpired(args[0], kwargs['timeout'])
                    return argparse.Namespace(returncode=exit_code)

                with patch.multiple(runner.previous_runtime_fixture, ARCHIVE_BYTES=len(content),
                                    ARCHIVE_SHA256=hashlib.sha256(content).hexdigest()), \
                        patch.object(runner.previous_runtime_report, 'verify', return_value={'status': 'PASS'}) as receipt, \
                        patch.object(runner.subprocess, 'run', side_effect=child_result):
                    item = runner.run_one(inputs, self.row, self.directory)
                self.assertEqual(item['status'], expected)
                self.assertEqual(item['previousRuntimeArchiveRecheck'], 'FAILED')
                if exit_code is None:
                    self.assertEqual(item['errorType'], 'TimeoutExpired')
                else:
                    self.assertEqual(item['exitCode'], exit_code)
                self.assertEqual(item.get('childExitStatus'), 'PASS' if exit_code == 0 else None)
                self.assertEqual(receipt.call_count, int(exit_code == 0))

    def test_missing_child_report_cannot_count_as_archive_pass(self):
        digest = hashlib.sha256(self.good_bytes).hexdigest()
        with patch.multiple(runner.previous_runtime_fixture, ARCHIVE_BYTES=len(self.good_bytes), ARCHIVE_SHA256=digest), \
                patch.object(runner, 'ROOT', self.directory.resolve()), \
                patch.object(runner.subprocess, 'run', return_value=argparse.Namespace(returncode=0)):
            item = runner.run_one(self.inputs(None, self.good), self.row, self.directory)
        self.assertEqual((item['status'], item['exitCode']), ('FAILED', 0))
        self.assertEqual(item['previousRuntimeArchiveRecheck'], 'PASS')
        self.assertEqual(item['error'], 'HOST_PREVIOUS_RUNTIME_REPORT_INVALID')

    def test_archive_report_binds_fresh_output_and_module_receipts(self):
        verifier = runner.previous_runtime_report
        root = self.directory.resolve()
        folder = root / 'app/build/build193-java-chain-test-only'
        folder.mkdir(parents=True)
        # Use the actual selected chain metadata; all receipts below are synthetic.
        chains, _ = verifier.load_chains(ROOT / 'app/src/main/assets', verifier.VERSION)
        report_file = folder / 'result.json'
        prod = root / 'app/src/main/java/com/deepseekharness/app/util'
        prod.mkdir(parents=True)
        hashes = {}
        for name in ('ManagedPatchChain.java', 'ExactTextPatch.java'):
            data = b'test-only ' + name.encode()
            (prod / name).write_bytes(data)
            hashes[name] = hashlib.sha256(data).hexdigest()
        rows = []
        for i, (module, chain) in enumerate(chains.items()):
            names = [name for name, _, _ in chain]
            absent = module in verifier.ABSENT
            rows.append(dict(module=module, recipes=names, previousPatchCounts=dict.fromkeys(names, 0),
                             previousModule=verifier.OLD_FRONTEND if module.startswith('@deepseek-ai/dsh-web-frontend/dist/assets/index-') else module,
                             sourceSha256='1'*64, currentSha256='2'*64, previousSha256=None if absent else '3'*64,
                             predecessorPartialVariantsExecuted=0,
                             predecessorControl='not-applicable' if absent else 'no-signed-predecessor-patches'))
            target = folder / str(i)
            target.mkdir()
            (target / 'name.txt').write_bytes(module.encode())
            (target / 'predecessor-executed-count.txt').write_bytes(b'0')
        obj = dict(historicalInput='actual build212 archive', previousApkSha256=None, previousApkUrl=None,
                   previousBuild=212, previousGeneration='0.2.1-rc.3', previousArchiveSha256=child.OLD_ARCHIVE_SHA,
                   currentDshVersion=verifier.VERSION, exactNewApkValidation=False, apkSha256=None, deviceValidation=False,
                   productionAlgorithmSha256=hashes, output=str(folder), status='PASS', exitCode=0,
                   activeModuleCount=len(chains), modules=rows, predecessorExecutionReceiptsComplete=True,
                   predecessorPartialVariants=0, predecessorNegativeControls=[])
        correct = json.dumps(obj).encode()
        report_file.write_bytes(correct)
        with patch.object(verifier, 'load_chains', return_value=(chains, [])):
            verify = lambda before=set(): verifier.verify(root, before, child.OLD_ARCHIVE_SHA)
            self.assertEqual(verify()['moduleCount'], len(chains))
            with self.assertRaisesRegex(ValueError, 'HOST_PREVIOUS_RUNTIME_REPORT_INVALID'):
                verify({folder})
            for blob in ((b'{"status":"PASS",'+correct[1:]), json.dumps(dict(obj, modules=rows[:-1])).encode(),
                         json.dumps(dict(obj, previousApkSha256='1'*64)).encode()):
                report_file.write_bytes(blob)
                with self.assertRaisesRegex(ValueError, 'HOST_PREVIOUS_RUNTIME_REPORT_INVALID'):
                    verify()
            report_file.write_bytes(correct)
            (folder/'0/predecessor-executed-count.txt').write_bytes(b'1')
            with self.assertRaisesRegex(ValueError, 'HOST_PREVIOUS_RUNTIME_REPORT_INVALID'):
                verify()
            (folder/'0/predecessor-executed-count.txt').write_bytes(b'0')
            (folder.parent/'build193-java-chain-extra').mkdir()
            with self.assertRaisesRegex(ValueError, 'HOST_PREVIOUS_RUNTIME_REPORT_INVALID'):
                verify()

    def test_archive_supply_only_publishes_verified_member(self):
        supply = load('previous_fixture_test_supply', 'fetch-previous-runtime-archive.py')
        self.assertEqual(supply.END - supply.START + 1, supply.fixture.ARCHIVE_BYTES)
        self.assertEqual(supply.fixture.ARCHIVE_SHA256, child.OLD_ARCHIVE_SHA)
        self.assertFalse(supply.trusted('https://example.invalid/same.zip'))
        self.assertFalse(supply.trusted('https://github.com/old.apk'))
        self.assertFalse(supply.trusted('http://github.com/same.zip'))
        target = self.directory / 'verified.bin'
        body = b'test-only archive member'
        with patch.multiple(supply, START=10, END=9+len(body), ZIP_SIZE=100,
                            RANGE=f'bytes=10-{9+len(body)}', CRC=zlib.crc32(body)), \
                patch.multiple(supply.fixture, ARCHIVE_BYTES=len(body), ARCHIVE_SHA256=hashlib.sha256(body).hexdigest()):
            def opener(data, status=206, origin=supply.URL, encoding='identity', range_header=None):
                def open_url(request, timeout):
                    self.assertEqual(request.get_header('Range'), supply.RANGE)
                    self.assertEqual(request.get_header('Accept-encoding'), 'identity')
                    response = io.BytesIO(data)
                    response.status, response.url = status, origin
                    response.headers = {'Content-Range': range_header or f'bytes 10-{9+len(body)}/100',
                                        'Content-Encoding': encoding}
                    return response
                return open_url
            negative = [opener(body, status=200), opener(body, range_header='bytes 0-0/100'),
                        opener(body, encoding='gzip'), opener(body, origin='https://example.invalid/wrong'),
                        opener(body[:-1]), opener(b'X'+body[1:]), opener(body+b'X')]
            for i, mock in enumerate(negative):
                item = self.directory / f'rejected-{i}.bin'
                with self.assertRaisesRegex(ValueError, 'HISTORICAL_FIXTURE_'):
                    supply.fetch(item, mock)
                self.assertFalse(item.exists())
            supply.fetch(target, opener(body))
            self.assertEqual(target.read_bytes(), body)
            with self.assertRaisesRegex(ValueError, 'TARGET_EXISTS'):
                supply.fetch(target, opener(body))


if __name__ == '__main__':
    if not __debug__:
        raise RuntimeError('TEST_ASSERTIONS_REQUIRE_UNOPTIMIZED_PYTHON')
    unittest.main()

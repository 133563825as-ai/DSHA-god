"""Check the fresh build212 archive-mode Java receipt, not APK upgrade evidence."""
import hashlib
import json
import re

from runtime_stable_patches import load_chains

VERSION = '0.2.2-rc.1'
OLD_FRONTEND = '@deepseek-ai/dsh-web-frontend/dist/assets/index-BXV-oxvX.js'
ABSENT = frozenset(('@deepseek-ai/dsh-tools/lib/pipeline.js', '@deepseek-ai/dsh-official-bundles/lib/index.js',
                    '@deepseek-ai/dsh-client-ui-file-actions/lib/client.js'))


def require(ok):
    if not ok:
        raise ValueError('HOST_PREVIOUS_RUNTIME_REPORT_INVALID')


def unique(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs))
    return result


def read(path, limit):
    require(path.resolve() == path and path.is_file() and 0 < path.stat().st_size < limit)
    return path.read_bytes()


def directories(build):
    return set(build.glob('build193-java-chain-*'))


def verify(root, before, archive_sha):
    folders = directories(root / 'app/build')
    require(before <= folders and len(folders - before) == 1)
    folder, = folders - before
    raw = read(folder / 'result.json', 4 * 2**20)
    report = json.loads(raw, object_pairs_hook=unique)
    chains, _ = load_chains(root / 'app/src/main/assets', VERSION)
    # A new runtime profile with predecessor variants needs a reviewed verifier.
    require(ABSENT <= chains.keys() and not any(patches.previous for chain in chains.values() for _, patches, _ in chain))
    production = root / 'app/src/main/java/com/deepseekharness/app/util'
    hashes = {name: hashlib.sha256((production / name).read_bytes()).hexdigest()
              for name in ('ManagedPatchChain.java', 'ExactTextPatch.java')}
    scalar = dict(historicalInput='actual build212 archive', previousApkSha256=None, previousApkUrl=None,
                  previousBuild=212, previousGeneration='0.2.1-rc.3', previousArchiveSha256=archive_sha,
                  currentDshVersion=VERSION, exactNewApkValidation=False, apkSha256=None, deviceValidation=False,
                  productionAlgorithmSha256=hashes, output=str(folder), status='PASS', exitCode=0,
                  activeModuleCount=len(chains), predecessorExecutionReceiptsComplete=True,
                  predecessorPartialVariants=0, predecessorNegativeControls=[])
    require(type(report) is dict and all(k in report and type(report[k]) is type(v) and report[k] == v
                                         for k, v in scalar.items()))
    rows = report['modules']
    require(type(rows) is list and len(rows) == len(chains))
    seen = set()
    for i, row in enumerate(rows):
        require(type(row) is dict and type(row.get('module')) is str)
        module = row['module']
        require(module in chains and module not in seen)
        seen.add(module)
        names = [name for name, _, _ in chains[module]]
        require(row.get('recipes') == names)
        old = OLD_FRONTEND if module.startswith('@deepseek-ai/dsh-web-frontend/dist/assets/index-') else module
        absent = module in ABSENT
        fields = ['sourceSha256', 'currentSha256'] + ([] if absent else ['previousSha256'])
        require(row.get('previousModule') == old and 'previousSha256' in row
                and (not absent or row['previousSha256'] is None)
                and all(type(row.get(k)) is str and re.fullmatch('[a-f0-9]{64}', row[k]) for k in fields))
        counts = row.get('previousPatchCounts')
        require(type(counts) is dict and set(counts) == set(names) and all(type(n) is int and n == 0 for n in counts.values()))
        require(type(row.get('predecessorPartialVariantsExecuted')) is int and row['predecessorPartialVariantsExecuted'] == 0
                and row.get('predecessorControl') == ('not-applicable' if absent else 'no-signed-predecessor-patches'))
        require(read(folder / str(i) / 'name.txt', 4096) == module.encode()
                and read(folder / str(i) / 'predecessor-executed-count.txt', 2) == b'0')
    return {'status': 'PASS', 'moduleCount': len(rows), 'reportSha256': hashlib.sha256(raw).hexdigest()}

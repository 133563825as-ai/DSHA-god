"""Validate only the selected Web/PTY JVM evidence; not a release-gate reader."""
import hashlib
import json
from pathlib import Path
import xml.etree.ElementTree as ET

PREFIX = 'com.deepseekharness.app.ui.'
CASE_GROUPS = {
    PREFIX+'WebBackgroundPageLifecycleTest': (
        'recreatingWebAndTerminalKeepsSessionsAndRejectsRetiredCallbacks',
        'lateRetainedRendererCallbackCannotDisposeAReplacementPage',
        'changedWebSessionDestroysTheKeeperPageInsteadOfReusingIt',
        'finishingActivityDestroysThePageAndKeeperReleasesIt',
    ),
    PREFIX+'TerminalActivityLifecycleTest': (
        'sameProcessRecreateKeepsOwnerAndDoesNotCreateCommands',
        'staleProcessBundleDoesNotRecoverOldIdentityOrAutocreate',
    ),
}


def inspect(directory, exit_code, began_ns):
    """Caller binds source, worker, start time, and fresh output separately."""
    assert __debug__ and directory.is_dir() and directory.resolve() == directory
    expected = {directory/('TEST-'+name+'.xml'): (name, cases) for name, cases in CASE_GROUPS.items()}
    assert set(directory.glob('TEST-*.xml')) == expected.keys()
    outcomes = {}
    for path, (owner, methods) in expected.items():
        st = path.stat()
        assert path.resolve() == path and path.is_file() and 0 < st.st_size < 2**20 and st.st_mtime_ns >= began_ns
        raw = path.read_bytes()
        assert b'<!DOCTYPE' not in raw.upper() and b'<!ENTITY' not in raw.upper()
        suite = ET.fromstring(raw)
        assert suite.tag == 'testsuite' and suite.get('name') == owner
        nodes = suite.findall('testcase')
        assert len(nodes) == len(methods) and {n.get('name') for n in nodes} == set(methods)
        counts = dict(tests=len(nodes), failures=0, errors=0, skipped=0)
        for node in nodes:
            assert node.get('classname') == owner
            states = [x.tag for x in node if x.tag in ('failure', 'error', 'skipped')]
            assert len(states) <= 1
            if states:
                counts[{'failure':'failures', 'error':'errors', 'skipped':'skipped'}[states[0]]] += 1
            outcomes[owner+'.'+node.get('name')] = states[0].upper() if states else 'PASS'
        assert all(int(suite.get(k, '0')) == v for k,v in counts.items())
    passed = exit_code == 0 and all(status == 'PASS' for status in outcomes.values())
    return dict(passed=passed, gradleExit=exit_code, cases=outcomes, xmlSetSha256=hashlib.sha256(
        json.dumps([(p.name,hashlib.sha256(p.read_bytes()).hexdigest()) for p in sorted(expected)], separators=(',', ':')).encode()).hexdigest(),
        formalHostVerified=False, formalAdmission=False, deviceValidated=False)

"""Prepare a tiny offline Gradle lifecycle fixture from the exact checked-in probe.

Usage: python -IB prepare_repository_contract_fixture.py INIT NEW_DIRECTORY
Run each case on an isolated CI runner with a pinned Gradle distribution, --offline
and a network namespace. No product source, dependencies, tests or cache required.
"""
from pathlib import Path
import sys


def prepare(init: Path, dest: Path):
    raw = init.read_bytes()
    delimiter = b"\nprintln 'B368_KOTLIN_BOUNDARY=INIT_ENTER'\n"
    prefix, sep, _ = raw.partition(delimiter)
    if not sep or prefix.count(b'final class B368RepositoryContract {') != 1:
        raise ValueError('INIT_CONTRACT_NOT_FOUND')
    dest.mkdir()
    (dest / 'settings.gradle').write_text('''pluginManagement {
    repositories {
        google()
        maven { name = 'CentralMirrorB368'; url = uri('https://maven-central.storage-download.googleapis.com/maven2/') }
        gradlePluginPortal()
    }
}
rootProject.name = 'b368-repository-contract-fixture'
''', encoding='ascii', newline='\n')
    (dest / 'build.gradle').write_text('''buildscript {
    repositories {
        google()
        maven { name = 'CentralMirrorB368'; url = uri('https://maven-central.storage-download.googleapis.com/maven2/') }
        gradlePluginPortal()
    }
}
plugins { id 'base' }
tasks.register('checkRepositoryContractFixture') {
    doLast { println 'B368_REPO_FIXTURE_TASK=PASS' }
}
''', encoding='ascii', newline='\n')
    check = b'''
def mode = gradle.startParameter.projectProperties.get('b368RepoFixture')
if (!(mode in ['MATCH', 'WRAPPER_URI', 'ORDER'])) throw new GradleException('B368_REPO_FIXTURE_BAD_MODE')
gradle.settingsEvaluated { st ->
    if (mode == 'WRAPPER_URI') {
        // Keep wrapper name and order but change only the delegate endpoint before wrapping.
        st.getPluginManagement().getRepositories().getByName('CentralMirrorB368')
            .setUrl(URI.create('https://invalid.example/maven2/'))
    }
}
gradle.projectsEvaluated {
    def repos = gradle.getRootProject().getBuildscript().getRepositories().toList()
    if (mode == 'ORDER' && repos.size() == 6) Collections.swap(repos, 3, 4)
    def names = ['Google', 'CentralMirrorB368', 'Gradle Central Plugin Repository']
    def urls = ['https://dl.google.com/dl/android/maven2',
        'https://maven-central.storage-download.googleapis.com/maven2', 'https://plugins.gradle.org/m2']
    if (!B368RepositoryContract.verify(repos, names, urls)) {
        println 'B368_REPO_FIXTURE_CONTRACT=REFUSED'
        throw new GradleException('B368_REPO_FIXTURE_CONTRACT_REFUSED')
    }
    println 'B368_REPO_FIXTURE_CONTRACT=PASS'
}
'''
    (dest / 'fixture.init.gradle').write_bytes(prefix + b'\n' + check)


if __name__ == '__main__':
    if len(sys.argv) != 3:
        raise SystemExit('USAGE_INIT_AND_NEW_DIRECTORY')
    prepare(Path(sys.argv[1]), Path(sys.argv[2]))

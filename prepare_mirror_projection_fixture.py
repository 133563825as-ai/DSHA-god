"""Generate synthetic frozen-source fixtures for the clean-tree Maven mirror projection."""
from hashlib import sha256
from pathlib import Path
import sys

SETTINGS = b'''pluginManagement { repositories { google(); mavenCentral(); gradlePluginPortal() } }
dependencyResolutionManagement {
    repositoriesMode.set(RepositoriesMode.FAIL_ON_PROJECT_REPOS)
    repositories {
        google(); mavenCentral(); maven { url 'https://jitpack.io' }; maven { url 'https://maven.mozilla.org/maven2/' }
    }
}
rootProject.name = 'mirror-projection-fixture'
'''
BUILD = b'''buildscript { repositories { google(); mavenCentral(); gradlePluginPortal() } }
plugins { id 'base' }
tasks.register('checkProjectionFixture') {
    doLast { println 'B368_PROJECTION_FIXTURE_TASK=PASS' }
}
'''
LOCK = b'<verification-metadata><components/></verification-metadata>\n'


def prepare(source: Path, dest: Path, mode: str):
    if mode not in ('MATCH', 'SOURCE_DRIFT'):
        raise ValueError('FIXTURE_MODE')
    init = source.read_bytes()
    expected = {
        b'374e47e50d784456d86537a95716970de0e0c838e614ddf49c6e80064db1e56d': SETTINGS,
        b'ac7b38b67f1516d6e19bac8da0353ce3dd58143982ef9783ab905202a5d9363d': BUILD,
        b'ecd1db829722c4c414e180e4839670e6fe905fb89d171bc53a1a4018d1a49d26': LOCK,
    }
    for old, payload in expected.items():
        if init.count(old) != 1:
            raise ValueError('FIXTURE_PINS')
        init = init.replace(old, sha256(payload).hexdigest().encode())
    dest.mkdir()
    (dest / 'settings.gradle').write_bytes(SETTINGS + (b'// drift\n' if mode == 'SOURCE_DRIFT' else b''))
    (dest / 'build.gradle').write_bytes(BUILD)
    (dest / 'gradle').mkdir()
    (dest / 'gradle/verification-metadata.xml').write_bytes(LOCK)
    (dest / 'fixture.init.gradle').write_bytes(init + b'''
gradle.projectsEvaluated {
    def urls = ['https://dl.google.com/dl/android/maven2/', B368MirrorProjection.MIRROR.toString(), B368MirrorProjection.PORTAL]
    def names = ['Google', 'MavenRepo', 'Gradle Central Plugin Repository']
    def all = gradle.getRootProject().getBuildscript().getRepositories().toList()
    if (all.size() != 6) throw new GradleException('B368_PROJECTION_FIXTURE_COUNT')
    if (all[0..2].collect { it.getUrl().toString() } != urls || all[0..2].collect { it.getName() } != names)
        throw new GradleException('B368_PROJECTION_FIXTURE_DIRECT')
    if (all[3..5].collect { it.getName() } != names.collect { '__plugin_repository__' + it })
        throw new GradleException('B368_PROJECTION_FIXTURE_WRAPPERS')
    println 'B368_PROJECTION_FIXTURE_ROOT=PASS'
}
''')


if __name__ == '__main__':
    if len(sys.argv) != 4:
        raise SystemExit('USAGE_PROJECTION_NEW_DIR_MODE')
    prepare(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3])

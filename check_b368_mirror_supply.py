"""Require all four Debug and three tool inventories from the same mirror worker."""
import hashlib
import json
from pathlib import Path
import sys
from xml.etree import ElementTree as ET

LOCK = 'ecd1db829722c4c414e180e4839670e6fe905fb89d171bc53a1a4018d1a49d26'
DEBUG = {
    'standardDebugCompileClasspath': (61, '05a6d85d950e993d8c88ece93d2456631d7db455a5b6a3db120b1890e48335fd'),
    'standardDebugRuntimeClasspath': (69, 'ab826e0341033f41e28f39d68dc77161c37a944fedfe5b18d883b17f6dbabd72'),
    'standardDebugUnitTestCompileClasspath': (89, '177aede8442f2c7ea92fc017bfc271cd9c7da545dfb38ea89cd7b544bd7ae275'),
    'standardDebugUnitTestRuntimeClasspath': (101, 'e6a8425d947ea1777cdac8feff45fec811bed843060453567d812bc52e0a2a17'),
}
KOTLIN = {
    'kotlinBuildToolsApiClasspath': (15, 'd05831a0a46af1f62c46592f8da73466a7d0f15fd41516f4ae72675092b456f1'),
    'kotlinCompilerClasspath': (7, '0e5f36a5e68d77a04b2cba01ebdd81f8b44659a2e950538f6c39284a3b10ac75'),
}
NAMES = {'Google', 'MavenRepo', 'maven', 'maven2'}
AAPT = ('com.android.tools.build:aapt2:9.1.1-14792394', 'aapt2-9.1.1-14792394-linux.jar')
AAPT_SHA = 'e7ae17af6e4093c771243e82d66462353de87befaac206bfb43e557ac1c34440'
FIELDS = {'gav', 'file', 'bytes', 'sha256', 'origin'}


def pinned_lock(raw):
    assert hashlib.sha256(raw).hexdigest() == LOCK
    pins = {}
    for comp in ET.fromstring(raw).findall('./{*}components/{*}component'):
        gav = ':'.join(comp.get(x) for x in ('group', 'name', 'version'))
        for art in comp.findall('{*}artifact'):
            pair = gav, art.get('name')
            assert pair not in pins
            pins[pair] = {x.get('value') for x in art.findall('{*}sha256')}
    return pins


def digest(rows):
    return hashlib.sha256(json.dumps(rows, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def rows_checked(rows, pins):
    assert isinstance(rows, list) and rows and len(rows) <= 128
    for row in rows:
        assert row.keys() == FIELDS and row['origin'] in NAMES
        assert type(row['bytes']) is int and row['bytes'] > 0
        assert row['sha256'] in pins.get((row['gav'], row['file']), set())
    identity = [(r['gav'], r['file'], r['sha256']) for r in rows]
    assert sorted(set(identity)) == identity


def compare(root, pins, debug=DEBUG, kotlin=KOTLIN):
    def load(name):
        p = root/name
        assert 0 < p.stat().st_size < 2**20
        return json.loads(p.read_bytes())

    result = []
    for stem, table in (('jvm', debug), ('kotlin', kotlin)):
        online, offline = [load(f'{stem}-{scope}.json') for scope in ('online', 'offline')]
        assert online['offline'] is False and offline['offline'] is True
        if stem == 'kotlin':
            assert online['mode'] == offline['mode'] == 'kotlin'
        assert online['configurations'] == offline['configurations']
        assert offline['configurations'].keys() == table.keys()
        for name, (count, sha) in table.items():
            rows = offline['configurations'][name]
            rows_checked(rows, pins)
            baseline = rows
            if stem == 'kotlin':
                # The prior mirror lane labeled this exact same projected repo CentralMirrorB368.
                assert all(r['origin'] == 'MavenRepo' for r in rows if r['gav'].startswith('org.jetbrains.kotlin:'))
                baseline = [dict(r, origin='CentralMirrorB368') if r['origin'] == 'MavenRepo' else r for r in rows]
            assert (len(rows), digest(baseline)) == (count, sha)
            result.append(f'B368_MIRROR_SUPPLY_LANE={name}:{count}:{digest(rows)}')
    online, offline = [load(f'aapt2-{scope}.json') for scope in ('online', 'offline')]
    assert online['offline'] is False and offline['offline'] is True and online['mode'] == offline['mode'] == 'aapt2'
    assert online['rows'] == offline['rows'] and len(offline['rows']) == 1
    row, = offline['rows']
    rows_checked([row], pins)
    assert (row['gav'], row['file']) == AAPT and row['origin'] == 'Google' and row['sha256'] == AAPT_SHA
    result.append(f'B368_MIRROR_SUPPLY_AAPT2=GOOGLE:1:{row["sha256"]}')
    return result


if __name__ == '__main__':
    assert __debug__ and len(sys.argv) == 2
    p = Path(sys.argv[1])
    for marker in compare(p, pinned_lock((p/'receiver/gradle/verification-metadata.xml').read_bytes())):
        print(marker)
    print('B368_MIRROR_SUPPLY_OFFLINE=PASS')

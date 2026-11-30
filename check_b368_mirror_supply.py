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


class SupplyRefused(AssertionError):
    pass


def require(condition, code):
    if not condition:
        raise SupplyRefused(code)


def pinned_lock(raw):
    require(hashlib.sha256(raw).hexdigest() == LOCK, 'LOCK_SHA256')
    pins = {}
    for comp in ET.fromstring(raw).findall('./{*}components/{*}component'):
        gav = ':'.join(comp.get(x) for x in ('group', 'name', 'version'))
        for art in comp.findall('{*}artifact'):
            pair = gav, art.get('name')
            require(pair not in pins, 'LOCK_DUPLICATE_ARTIFACT')
            pins[pair] = {x.get('value') for x in art.findall('{*}sha256')}
    return pins


def digest(rows):
    return hashlib.sha256(json.dumps(rows, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def rows_checked(rows, pins, label, *, preserve_multiplicity=False):
    require(isinstance(rows, list) and rows and len(rows) <= 128, label+':ROW_COUNT')
    for row in rows:
        require(isinstance(row, dict) and row.keys() == FIELDS, label+':ROW_FIELDS')
        require(row['origin'] in NAMES, label+':ROW_ORIGIN')
        require(type(row['bytes']) is int and row['bytes'] > 0, label+':ROW_BYTES')
        require(row['sha256'] in pins.get((row['gav'], row['file']), set()), label+':ROW_LOCK')
    identity = [(r['gav'], r['file'], r['sha256']) for r in rows]
    # Debug rows are the original artifact projection, not a unique component list.
    # Validate their multiplicity by the unchanged ordered baseline, never by deduplicating.
    if not preserve_multiplicity:
        require(len(set(identity)) == len(identity), label+':ROW_DUPLICATE')


def compare(root, pins, debug=DEBUG, kotlin=KOTLIN):
    def load(name):
        p = root/name
        require(p.is_file() and not p.is_symlink() and 0 < p.stat().st_size < 2**20, 'REPORT_FILE')
        return json.loads(p.read_bytes())

    result = []
    for stem, table in (('jvm', debug), ('kotlin', kotlin)):
        online, offline = [load(f'{stem}-{scope}.json') for scope in ('online', 'offline')]
        require(online['offline'] is False and offline['offline'] is True, stem+':OFFLINE_FLAG')
        if stem == 'kotlin':
            require(online['mode'] == offline['mode'] == 'kotlin', 'kotlin:MODE')
        require(online['configurations'].keys() == offline['configurations'].keys() == table.keys(), stem+':CONFIGURATIONS')
        for name, (count, sha) in table.items():
            rows = offline['configurations'][name]
            require(online['configurations'][name] == rows, name+':ONLINE_OFFLINE_DRIFT')
            rows_checked(rows, pins, name, preserve_multiplicity=(stem == 'jvm'))
            baseline = rows
            if stem == 'kotlin':
                # The prior mirror lane labeled this exact same projected repo CentralMirrorB368.
                require(all(r['origin'] == 'MavenRepo' for r in rows if r['gav'].startswith('org.jetbrains.kotlin:')), name+':KOTLIN_ORIGIN')
                baseline = [dict(r, origin='CentralMirrorB368') if r['origin'] == 'MavenRepo' else r for r in rows]
            require(len(rows) == count, name+':BASELINE_COUNT')
            require(digest(baseline) == sha, name+':BASELINE_DIGEST')
            result.append(f'B368_MIRROR_SUPPLY_LANE={name}:{count}:{digest(rows)}')
    online, offline = [load(f'aapt2-{scope}.json') for scope in ('online', 'offline')]
    require(online['offline'] is False and offline['offline'] is True and online['mode'] == offline['mode'] == 'aapt2', 'aapt2:MODE')
    require(online['rows'] == offline['rows'], 'aapt2:ONLINE_OFFLINE_DRIFT')
    require(len(offline['rows']) == 1, 'aapt2:ROW_COUNT')
    row, = offline['rows']
    rows_checked([row], pins, 'aapt2')
    require((row['gav'], row['file']) == AAPT and row['origin'] == 'Google' and row['sha256'] == AAPT_SHA, 'aapt2:IDENTITY')
    result.append(f'B368_MIRROR_SUPPLY_AAPT2=GOOGLE:1:{row["sha256"]}')
    return result


if __name__ == '__main__':
    assert __debug__ and len(sys.argv) == 2
    p = Path(sys.argv[1])
    try:
        markers = compare(p, pinned_lock((p/'receiver/gradle/verification-metadata.xml').read_bytes()))
    except SupplyRefused as error:
        print(f'B368_MIRROR_SUPPLY_REFUSED={error}')
        raise SystemExit(1) from None
    except (OSError, ValueError, TypeError, KeyError, AttributeError, ET.ParseError):
        print('B368_MIRROR_SUPPLY_REFUSED=INPUT_FORMAT_OR_IO')
        raise SystemExit(1) from None
    print(*markers, sep='\n')
    print('B368_MIRROR_SUPPLY_OFFLINE=PASS')

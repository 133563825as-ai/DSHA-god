"""Project one private Robolectric supplier result into the full JVM reader's bounded markers."""
import hashlib
from pathlib import Path
import re
import runpy
import sys

from robo_supply_once import PIN

WAIT = re.compile(rb'B368_ROBO_RETRY_AFTER=(missing|invalid|over_7d|[0-9]{1,6})')
COUNT = re.compile(rb'B368_ROBO_SUPPLY_VERIFIED=([0-5])')
REASON = re.compile(rb'B368_ROBO_SUPPLY_REASON=(HTTP_[1-5][0-9]{2}|HTTP_OTHER|RESPONSE_SHAPE)')


def markers(log, exit_code, observed_count):
    if len(log) > 2**20 or type(exit_code) is not int or not 0 <= exit_code <= 255 or not 0 <= observed_count <= 5:
        raise ValueError('ROBO_RECEIPT_INPUT')
    lines = log.splitlines()

    def one(prefix, pattern):
        values = [pattern.fullmatch(line) for line in lines if line.startswith(prefix)]
        if len(values)>1 or (values and values[0] is None):
            raise ValueError('ROBO_RECEIPT_MARKER')
        return values[0][1].decode('ascii') if values else None

    reported = one(b'B368_ROBO_SUPPLY_VERIFIED=', COUNT)
    wait = one(b'B368_ROBO_RETRY_AFTER=', WAIT)
    reason = one(b'B368_ROBO_SUPPLY_REASON=', REASON)
    if reported is not None and int(reported)!=observed_count:
        raise ValueError('ROBO_RECEIPT_BYTES_MISMATCH')
    if (reason=='HTTP_429') != (wait is not None) or (wait and wait.isdigit() and int(wait)>604800):
        raise ValueError('ROBO_RECEIPT_WAIT_CONTRADICTION')
    if exit_code==0 and (observed_count!=5 or reported!='5' or reason or wait):
        raise ValueError('ROBO_RECEIPT_FALSE_SUCCESS')
    out = [f'B368_ROBO_SUPPLY_EXIT={exit_code}', f'B368_ROBO_SUPPLY_VERIFIED={observed_count}',
           'B368_ROBO_SUPPLY_LOG_SHA256='+hashlib.sha256(log).hexdigest()]
    if exit_code:
        if exit_code==124:
            out.append('B368_ROBO_SUPPLY_REASON=WALL_TIMEOUT')
        if reason in {'HTTP_429','HTTP_403','HTTP_404'}:
            out.append('B368_ROBO_SUPPLY_REASON='+reason)
        elif reason and re.fullmatch(r'HTTP_5[0-9]{2}',reason):
            out.append('B368_ROBO_SUPPLY_REASON=HTTP_5XX')
        elif exit_code!=124:
            out.append('B368_ROBO_SUPPLY_REASON=UNCLASSIFIED')
        if wait is not None:
            out.append('B368_ROBO_RETRY_AFTER='+wait)
    return out


def project(repo, directory, log_path, exit_code):
    tools = repo/'tools'
    for name, digest in PIN.items():
        if hashlib.sha256((tools/name).read_bytes()).hexdigest()!=digest:
            raise ValueError('ROBO_RECEIPT_PIN_MISMATCH')
    original = runpy.run_path(str(tools/'prepare-robolectric-sdks.py'))
    lock = original['load_lock'](tools/'robolectric-sdk.lock.json')
    if len(lock['jars'])!=5:
        raise ValueError('ROBO_RECEIPT_LOCK_COUNT')
    if directory.is_symlink() or (directory.exists() and (not directory.is_dir() or directory.resolve()!=directory.absolute())):
        raise ValueError('ROBO_RECEIPT_DIRECTORY')
    count = sum(original['matches'](directory/original['file_name'](lock,row), row) for row in lock['jars'])
    with log_path.open('rb') as stream:
        log = stream.read(2**20+1)
    return markers(log,exit_code,count)


if __name__=='__main__':
    if not __debug__ or len(sys.argv)!=5 or not re.fullmatch(r'0|[1-9][0-9]{0,2}',sys.argv[4]):
        raise SystemExit('ROBO_RECEIPT_USAGE')
    try:
        output = project(*map(Path,sys.argv[1:4]),int(sys.argv[4]))
    except OSError:
        raise SystemExit('ROBO_RECEIPT_IO') from None
    except ValueError as error:
        code = str(error)
        raise SystemExit(code if re.fullmatch(r'ROBO_RECEIPT_[A-Z0-9_]+',code) else 'ROBO_RECEIPT_REFUSED') from None
    print(*output,sep='\n')

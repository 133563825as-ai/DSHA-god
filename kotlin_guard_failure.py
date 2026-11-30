"""Bounded failure marks for a future Kotlin mirror worker. Does not run Gradle."""
import re
from pathlib import Path
import sys

GUARDS = frozenset({'BOUND_MODE', 'INVOCATION', 'SOURCE_PINS', 'PROJECT_REPOSITORY',
    'MIRROR_REPOSITORIES', 'MIRROR_IDENTITY', 'PLUGIN_REPOSITORIES', 'MIRROR_BUILD_SOURCE',
    'BUILDSCRIPT_REPOSITORIES', 'IDENTITY', 'KOTLIN_ACTUAL_TASK', 'KOTLIN_CONFIGURATION',
    'KOTLIN_ARTIFACTS', 'KOTLIN_REPOSITORY', 'KOTLIN_TOOL_IDENTITY', 'TASK_GRAPH'})
MILESTONES = ('SETTINGS_OK', 'ROOT_BUILDSCRIPT_OK', 'TASK_GRAPH_OK', 'ARTIFACTS_OK')


def markers(raw):
    if len(raw) > 4*2**20:
        return ['B368_KOTLIN_LOCAL_STOP=LOG_SIZE']
    text = raw.decode('utf8', errors='replace')
    lines = set(text.splitlines())
    reached = [name for name in MILESTONES if 'B368_KOTLIN_BOUNDARY='+name in lines]
    codes = sorted(set(re.findall(r'\bB368_ACTUAL_ORIGIN_REFUSED:([A-Z_]+)\b',text)) & GUARDS)
    out = ['B368_KOTLIN_LOCAL_GUARD='+code for code in codes]
    if reached:
        out.append('B368_KOTLIN_LOCAL_BOUNDARY='+reached[-1])
    # A private stderr marker alone is not an authenticated response receipt.
    if 'B368_NET_STOP=RECEIPT_IO' in lines:
        out.append('B368_KOTLIN_LOCAL_TRANSPORT=RECEIPT_IO')
    return out or ['B368_KOTLIN_LOCAL_STOP=UNCLASSIFIED']


if __name__=='__main__':
    if len(sys.argv)!=2:
        raise SystemExit('USAGE_PRIVATE_GRADLE_LOG')
    with Path(sys.argv[1]).open('rb') as stream:
        result=markers(stream.read(4*2**20+1))
    print(*result,sep='\n')

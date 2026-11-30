"""Bounded failure marks for a future Kotlin mirror worker. Does not run Gradle."""
import re
from pathlib import Path
import sys

GUARDS = frozenset({'BOUND_MODE', 'INVOCATION', 'SOURCE_PINS', 'PROJECT_REPOSITORY',
    'MIRROR_REPOSITORIES', 'MIRROR_IDENTITY', 'PLUGIN_REPOSITORIES', 'MIRROR_BUILD_SOURCE',
    'BUILDSCRIPT_REPOSITORIES', 'IDENTITY', 'KOTLIN_ACTUAL_TASK', 'KOTLIN_CONFIGURATION',
    'KOTLIN_ARTIFACTS', 'KOTLIN_REPOSITORY', 'KOTLIN_TOOL_IDENTITY', 'TASK_GRAPH'})
MILESTONES = ('INIT_ENTER', 'SETTINGS_OK', 'PROJECTS_EVALUATED_ENTER', 'ROOT_BUILDSCRIPT_OK', 'TASK_GRAPH_OK', 'ARTIFACTS_OK')
CAUSES = {
    'org.gradle.api.internal.artifacts.ivyservice.TypedResolveException':'RESOLUTION',
    'org.gradle.internal.resolve.ModuleVersionNotFoundException':'MODULE_NOT_FOUND',
    'org.gradle.api.internal.artifacts.verification.exceptions.DependencyVerificationException':'DEPENDENCY_VERIFICATION',
    'org.gradle.api.UnknownTaskException':'TASK_NOT_FOUND',
    'groovy.lang.MissingPropertyException':'GROOVY_PROPERTY',
    'groovy.lang.MissingMethodException':'GROOVY_METHOD',
    'javax.net.ssl.SSLHandshakeException':'TLS_HANDSHAKE',
    'java.net.UnknownHostException':'DNS',
    'java.net.SocketTimeoutException':'SOCKET_TIMEOUT',
    'org.apache.http.conn.ConnectTimeoutException':'CONNECT_TIMEOUT',
    'java.util.concurrent.TimeoutException':'EXECUTION_TIMEOUT',
    'org.codehaus.groovy.control.MultipleCompilationErrorsException':'SCRIPT_COMPILE',
    'java.lang.NoClassDefFoundError':'CLASS_LOADING',
    'java.lang.ClassNotFoundException':'CLASS_LOADING',
}
CAUSE_LINE = re.compile(r'^\s*(?:Caused by: )?([A-Za-z_$][\w.$]*)(?::|\s*$)')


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
    for label in ('ROOT_PROJECT','APP_PROJECT'):
        flags = [status for status in ('OK','FAIL') if f'B368_KOTLIN_PROJECT={label}:{status}' in lines]
        if len(flags)>1:
            detail = 'CONTRADICTORY'
        elif flags:
            detail = flags[0]
        elif f'B368_KOTLIN_PROJECT={label}:STARTED' in lines:
            detail = 'STARTED'
        else:
            continue
        out.append(f'B368_KOTLIN_LOCAL_PROJECT={label}:{detail}')
    if re.search(r'(?m)^Gradle build daemon disappeared unexpectedly(?:\s|\()',text):
        out.append('B368_KOTLIN_LOCAL_DAEMON=DISAPPEARED')
    # Read only the exception section, never the arbitrary failure message or stack frames.
    private_frames = text.partition('\n* Exception is:\n')[2]
    kinds = []
    for line in private_frames.splitlines():
        match = CAUSE_LINE.match(line)
        if match and (kind := CAUSES.get(match[1])) is not None and kind not in kinds:
            kinds.append(kind)
    out.extend('B368_KOTLIN_LOCAL_CAUSE='+kind for kind in kinds[:4])
    if not reached and re.search(r'(?m)^> Could not compile initialization script\b', text):
        out.append('B368_KOTLIN_LOCAL_STOP=INIT_COMPILE_TEXT')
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

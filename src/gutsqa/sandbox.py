"""Ephemeral Docker container with only this task's assets mounted."""
import subprocess
import tempfile
import time
import uuid
from pathlib import Path

def run_python(item, condition, code):
    if not isinstance(code, str) or len(code) > 24000:
        return {'error': 'Expected Python source up to 24000 characters'}
    name = 'gutsqa-' + uuid.uuid4().hex
    command = ['docker', 'run', '--rm', '-i', '--name', name, '--pull=never', '--network=none',
               '--read-only', '--cap-drop=ALL', '--security-opt=no-new-privileges',
               '--user=65534:65534', '--pids-limit=48', '--memory=256m', '--memory-swap=256m',
               '--cpus=1', '--ulimit', 'fsize=1048576:1048576', '--log-driver=none',
               '--tmpfs', '/tmp:rw,noexec,nosuid,size=16m,mode=1777']
    files = [('xlsx', 'table.xlsx')]
    if condition == 'T+S':
        files.append(('ttl', 'schema.ttl'))
    for key, fname in files:
        path = Path(item[key]).resolve(strict=True)
        command.extend(['--mount', f'type=bind,src={path},dst=/input/{fname},readonly'])
    command.append('gutsqa-python:1')
    # A reader consumes at most the response budget; a verbose process is stopped.
    import threading
    with tempfile.TemporaryFile() as stdin:
        stdin.write(code.encode())
        stdin.seek(0)
        proc = subprocess.Popen(command, stdin=stdin, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        output = bytearray()
        def read():
            output.extend(proc.stdout.read(10001))
        reader = threading.Thread(target=read, daemon=True)
        reader.start()
        try:
            reader.join(20)
            if reader.is_alive() or len(output) > 10000:
                return {'error': 'Python time or output limit exceeded'}
            status = proc.wait(timeout=2)
            return {'exit_code': status, 'output': output.decode(errors='replace')}
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
            subprocess.run(['docker','rm','-f',name], capture_output=True, timeout=10)
            reader.join(timeout=2)
            proc.stdout.close()

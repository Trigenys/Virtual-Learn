"""Shared disposable software TPM helpers. Never use host device TCTI."""
import os,socket,subprocess,time
ENV={**os.environ,'TPM2TOOLS_TCTI':'swtpm:host=127.0.0.1,port=2321','LC_ALL':'C'}

def run(*args, allow_failure=False):
    result=subprocess.run(args,env=ENV,capture_output=True,timeout=10)
    if result.returncode and not allow_failure:
        raise RuntimeError(f'{args[0]} failed: {result.stderr.decode(errors="replace")[:1500]}')
    return result
def start(state, log):
    process=subprocess.Popen(['swtpm','socket','--tpm2','--tpmstate',f'dir={state}',
          '--server','type=tcp,port=2321,bindaddr=127.0.0.1',
          '--ctrl','type=tcp,port=2322,bindaddr=127.0.0.1',
          '--flags','not-need-init,startup-clear'],stdout=log,stderr=log)
    try:
        deadline=time.monotonic()+5
        while time.monotonic()<deadline:
            if process.poll() is not None: raise RuntimeError('swtpm exited')
            try:
                if run('tpm2_getcap','properties-fixed',allow_failure=True).returncode==0:
                    return process
            except subprocess.TimeoutExpired: pass
            time.sleep(.1)
        raise RuntimeError('swtpm startup timed out')
    except BaseException:
        process.kill();process.wait(timeout=5);raise
def stop(process, clean=True):
    if process.poll() is None:
        try:
            if clean: run('tpm2_shutdown','-c')
        finally:
            process.terminate()
            try: process.wait(timeout=5)
            except subprocess.TimeoutExpired: process.kill();process.wait(timeout=5)
def assert_free_ports():
    for port in (2321,2322):
        with socket.socket() as s: s.bind(('127.0.0.1',port))

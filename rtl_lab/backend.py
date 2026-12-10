"""Process-isolated backend, JSON-lines IPC, full build logs."""
import json
import os
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

SIMULATOR_EXECUTABLES = {'icarus': 'iverilog', 'verilator': 'verilator', 'ghdl': 'ghdl', 'nvc': 'nvc'}
VHDL_BACKENDS = ('ghdl', 'nvc')


class BackendError(RuntimeError): pass

class NativeBackend:
    supports_edge_breaks = True
    def __init__(self, project, files, timeout=120):
        self.tmp=tempfile.TemporaryDirectory(prefix='rtl-lab-'); self.path=Path(self.tmp.name)
        self.proc=None; self.sock=None; self.stream=None; self.log_file=None
        self.timeout=timeout; self.log_path=self.path/'simulation.log'; self.build=self.path/'build'
        try:
            root=self.path/'src'; root.mkdir()
            for rel,data in files.items():
                p=root/rel; p.parent.mkdir(parents=True,exist_ok=True); p.write_bytes(data)
            self.build.mkdir()
            server=socket.socket(); server.bind(('127.0.0.1',0)); server.listen(1); server.settimeout(.25)
            try:
                token=secrets.token_hex(24)
                cfg={'root':str(root),'build':str(self.build),'project':project,
                     'worker':{'token':token,'port':server.getsockname()[1],'tick_ps':project['tick_ps'],'backend':project['backend'],'seed':project['seed']}}
                config=self.path/'launch.json'; config.write_text(json.dumps(cfg))
                env=os.environ.copy(); env.update(project['environment'])
                self.log_file=self.log_path.open('wb')
                self.proc=subprocess.Popen([sys.executable,'-m','rtl_lab.launch',str(config)],stdout=self.log_file,stderr=subprocess.STDOUT,env=env,start_new_session=True)
                deadline=time.monotonic()+timeout
                while True:
                    try: self.sock,_=server.accept(); break
                    except socket.timeout:
                        if self.proc.poll() is not None: raise BackendError('Simulator exited before connecting')
                        if time.monotonic()>deadline: raise BackendError('Timed out building/starting simulator')
                self.sock.settimeout(timeout); self.stream=self.sock.makefile('rwb')
                hello=self._read()
                if hello.pop('token',None)!=token: raise BackendError('Unexpected worker connection')
                if not hello.get('ok'): raise BackendError(hello.get('error','Worker initialization failed'))
                self.initial=hello
            finally: server.close()
        except BaseException as e:
            log=self.logs(); self.close(graceful=False)
            if isinstance(e,(KeyboardInterrupt,SystemExit)): raise
            raise BackendError(f'{e}\n{log}') from e
    def logs(self):
        try: return self.log_path.read_text(errors='replace')
        except OSError: return ''
    def _read(self):
        line=self.stream.readline()
        if not line: raise BackendError('Simulation worker disconnected')
        return json.loads(line)
    def request(self, cmd):
        try:
            self.stream.write(json.dumps(cmd,separators=(',',':')).encode()+b'\n'); self.stream.flush()
            r=self._read()
            if not r.get('ok'): raise BackendError(r.get('error','Unknown simulator error'))
            return r
        except (OSError,ValueError,BackendError) as e:
            raise BackendError(f'{e}\n{self.logs()}') from e
    def export_native(self, path, backend, top):
        """Finalize a disposable replay process before copying the simulator trace."""
        expected={'icarus':f'{top}.fst','verilator':'dump.vcd','ghdl':f'{top}.ghw','nvc':f'{top}.fst'}[backend]
        path=Path(path)
        if path.suffix.lower()!=Path(expected).suffix: raise ValueError(f'{backend} native trace must use {Path(expected).suffix}')
        self.request({'op':'close'})
        try: self.proc.wait(timeout=self.timeout)
        except subprocess.TimeoutExpired as e: raise BackendError('Simulator did not finalize trace') from e
        if self.proc.returncode: raise BackendError(self.logs())
        artifact=self.build/expected
        if not artifact.is_file(): raise BackendError(f'Native waveform {expected} not generated\n{self.logs()}')
        shutil.copyfile(artifact,path); return path
    def close(self, graceful=True):
        if self.proc and self.proc.poll() is None:
            if graceful and self.sock and self.stream:
                try:
                    self.sock.settimeout(2); self.request({'op':'close'}); self.proc.wait(timeout=3)
                except Exception: pass
            if self.proc.poll() is None:
                try: os.killpg(self.proc.pid,signal.SIGTERM); self.proc.wait(timeout=2)
                except ProcessLookupError: pass
                except subprocess.TimeoutExpired:
                    try: os.killpg(self.proc.pid,signal.SIGKILL)
                    except ProcessLookupError: pass
                    self.proc.wait()
        if self.stream: self.stream.close(); self.stream=None
        if self.sock: self.sock.close(); self.sock=None
        if self.log_file: self.log_file.close(); self.log_file=None
        self.tmp.cleanup()

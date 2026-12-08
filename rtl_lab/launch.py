"""Build and launch via cocotb's standard runner, in a disposable subprocess."""
import json
import os
import shutil
import sys
from pathlib import Path
from cocotb_tools.runner import get_runner
from .metadata import discover

def main():
    cfg=json.loads(Path(sys.argv[1]).read_text()); root=Path(cfg['root']); build=Path(cfg['build']); build.mkdir(parents=True,exist_ok=True)
    spec=cfg['project']; backend=spec['backend']; sources=[root/p for p in spec['sources']]
    for rel in spec['assets']:
        dest=build/rel; dest.parent.mkdir(parents=True,exist_ok=True); shutil.copyfile(root/rel,dest)
    args=list(spec['build_args']); test_args=list(spec['test_args'])
    if backend=='verilator':
        args=['--timing','-Wno-fatal',*args]
    if backend=='ghdl':
        if not any(a.startswith('--std=') for a in args): args.insert(0,'--std=08')
        test_args=[*[a for a in args if a.startswith('--std=')],*test_args]
    runner=get_runner(backend)
    include_dirs=list(dict.fromkeys([root/p for p in spec['includes']]+([p.parent for p in sources] if backend!='ghdl' else [])))
    metadata, warning=discover({**spec,'build_args':args},sources,include_dirs,build)
    cfg['worker'].update(metadata=metadata,metadata_warning=warning)
    os.environ['RTL_LAB_WORKER_SPEC']=json.dumps(cfg['worker'])
    os.environ['GUI']='0'; os.environ['WAVES']='1' if spec['native_waves'] else '0'
    # Runner constructs PYTHONPATH from sys.path; include the package explicitly.
    sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
    runner.build(sources=sources,hdl_toplevel=spec['top'],build_dir=build,always=True,
                 includes=include_dirs,defines=spec['defines'],parameters=spec['parameters'],
                 build_args=args,timescale=('1ns','1ps') if backend!='ghdl' else None,waves=spec['native_waves'])
    runner.test(hdl_toplevel=spec['top'],hdl_toplevel_lang='vhdl' if backend=='ghdl' else 'verilog',
                test_module='rtl_lab.worker',seed=spec['seed'],test_args=test_args,plusargs=spec['plusargs'],
                parameters=spec['parameters'],build_dir=build,test_dir=build,waves=spec['native_waves'],gui=False)

if __name__=='__main__': main()

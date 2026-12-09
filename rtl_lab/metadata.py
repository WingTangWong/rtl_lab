"""Static direction information; no regex-based HDL parsing."""
import subprocess
import xml.etree.ElementTree as ET

def _vhdl(sources, top, cwd, build_args):
    cmd=['ghdl','--file-to-xml',*[x for x in build_args if x.startswith('--std=')],*map(str,sources)]
    r=subprocess.run(cmd,cwd=cwd,capture_output=True,text=True,check=True,timeout=90)
    root=ET.fromstring(r.stdout); result={}
    for el in root.iter():
        if el.get('kind')=='entity_declaration' and el.get('identifier','').lower()==top.lower():
            for p in el.findall('./port_chain/*'):
                if p.get('identifier'):
                    mode=p.get('mode','in').lower().removesuffix('_mode')
                    result[p.get('identifier')]={'direction':{'in':'input','out':'output','inout':'inout','buffer':'output'}.get(mode,'unknown'),'declared':True}
    return result

def _nvc(top, cwd, build_args, library):
    # Read the analyzed entity from NVC's compiler dump. It emits one
    # normalized declaration per port, including explicit direction modes.
    cmd = ['nvc', f'--work={library}', *build_args, '--dump', top]
    dump = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, check=True, timeout=90)
    modes = {'in': 'input', 'out': 'output', 'inout': 'inout', 'buffer': 'output'}
    ports = {}
    in_ports = False
    for line in dump.stdout.splitlines():
        line = line.strip()
        if line.startswith('port ('):
            in_ports = True
            line = line.removeprefix('port (').strip()
        if in_ports and line.startswith('signal '):
            name, separator, declaration = line.removeprefix('signal ').partition(' : ')
            if separator:
                mode = declaration.split(maxsplit=1)[0].lower()
                ports[name] = {'direction': modes.get(mode, 'unknown'), 'declared': True}
        if in_ports and (line.endswith(' );') or line == ');'):
            break
    return ports


def _sv(sources, top, includes, defines):
    import pyslang
    # Use Slang's driver so includes and preprocessor definitions are honored.
    import shlex
    from pyslang.driver import Driver, CommandLineOptions
    driver=Driver(); driver.addStandardArgs()
    args=['slang','--top',top,*[f'-I{x}' for x in includes],*[f'-D{k}={v}' for k,v in defines.items()],*map(str,sources)]
    if not driver.parseCommandLine(shlex.join(args), CommandLineOptions()) or not driver.processOptions() or not driver.parseAllSources():
        raise RuntimeError('Slang could not parse project options/sources')
    comp=driver.createCompilation(); root=comp.getRoot(); result={}
    def width(obj):
        try: return int(obj.type.bitWidth) or None
        except Exception: return None
    def walk(body, prefix=''):
        for p in (body.portList if hasattr(body,'portList') else body.getPortList()):
            name=prefix+p.name
            direction=getattr(p.direction,'name',str(p.direction).split('.')[-1]).lower()
            result[name]={'direction':{'in':'input','out':'output','inout':'inout','ref':'ref'}.get(direction,'unknown') if not prefix else 'internal','declared':True,'width':width(p)}
        for member in body:
            kind=type(member).__name__
            name=prefix+getattr(member,'name','')
            if kind=='InstanceSymbol' and member.name:
                walk(member.body,name+'.')
            elif kind in ('VariableSymbol','NetSymbol') and member.name:
                result.setdefault(name,{'direction':'internal','declared':True,'width':width(member)})
    for inst in root.topInstances:
        if inst.name==top: walk(inst.body)
    if not result: raise RuntimeError('Slang returned no declarations for requested top')
    return result

def discover(spec, sources, includes, cwd, *, library='top'):
    try:
        if spec['backend'] == 'ghdl':
            meta = _vhdl(sources, spec['top'], cwd, spec['build_args'])
        elif spec['backend'] == 'nvc':
            meta = _nvc(spec['top'], cwd, spec['build_args'], library)
        else:
            meta = _sv(sources, spec['top'], includes, spec['defines'])
        warning='' if meta else 'Static metadata returned no ports.'
    except Exception as e:
        meta={}; warning=f'Static metadata unavailable: {e}. Unknown directions require an explicit override.'
    for n,d in spec['directions'].items(): meta.setdefault(n,{}).update(direction=d,declared=True)
    return meta,warning

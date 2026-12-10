"""Static direction information; no regex-based HDL parsing."""
import re
import shlex
import subprocess
from pathlib import Path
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
    return _nvc_ports(dump.stdout, modes)


def _nvc_ports(dump, modes):
    ports = {}
    in_ports = False
    for line in dump.splitlines():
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


def _relative_source(path, root):
    if root is None:
        return Path(path).name
    try:
        return Path(path).resolve().relative_to(root).as_posix()
    except ValueError:
        return Path(path).name


def _nvc_design(top, cwd, build_args, library, sources, root):
    # NVC's analyzed-unit dump normalizes named direct entity instantiations.
    # Only plain named nets get arrows; expressions and unknown bindings are omitted.
    command = ['nvc', f'--work={library}', *build_args]

    def query(*args):
        return subprocess.run([*command, *args], cwd=cwd, capture_output=True,
                              text=True, check=True, timeout=15).stdout

    units = [line.split(':', 1)[0].strip().split('.')[-1]
             for line in query('--list').splitlines() if line.endswith(': Architecture')]
    definitions = {}
    source_lookup = {p.resolve(): _relative_source(p, root) for p in sources}
    for line in query('--print-deps').splitlines():
        target, sep, dependencies = line.partition(': ')
        if sep:
            for token in reversed(shlex.split(dependencies)):
                source = source_lookup.get(Path(token).resolve())
                if source:
                    definitions[Path(target).name.split('.')[-1].casefold()] = source
                    break
    modes = {'in': 'input', 'out': 'output', 'inout': 'inout', 'buffer': 'output'}
    name = r'[a-zA-Z][a-zA-Z0-9_]*'
    children = re.compile(
        rf'^  ({name}):\s+entity\s+[\w.]+?\.({name})(?:\(({name})\))?'
        rf'(?:\s+generic map \(.*?\))?\s+port map \((.*?)\);', re.M | re.S | re.I)
    simple_net = re.compile(name)
    inverters = re.compile(rf'^    ({name}) <= [^;]*?"not"\(({name})\);\n    wait on [^;]+;[ ]+-- static', re.M)
    design = []
    dump_cache = {}

    def dump(unit):
        if unit not in dump_cache:
            dump_cache[unit] = query('--dump', unit)
        return dump_cache[unit]

    def walk(entity, path='', bindings=None, arch=None, ancestors=()):
        if entity.casefold() in ancestors:
            return
        ports = _nvc_ports(dump(entity), modes)
        candidates = [unit for unit in units if unit.casefold().startswith(entity.casefold() + '-')]
        unit = next((u for u in candidates if u.casefold() == f'{entity}-{arch}'.casefold()), None) if arch else (
            candidates[0] if len(candidates) == 1 else None)
        body = dump(unit) if unit else ''
        logic = [f'{operand} ──▷○── {output}' for output, operand in inverters.findall(body)]
        design.append({'path': path, 'type': entity, 'ports': {n:m['direction'] for n,m in ports.items()},
                       'file': definitions.get((unit or entity).casefold()), 'bindings': bindings or {},
                       'logic': logic})
        for instance, target, architecture, port_map in children.findall(body):
            nets = {}
            associations = [entry.strip() for entry in port_map.split(',')]
            if all(simple_net.fullmatch(entry) for entry in associations):
                formals = _nvc_ports(dump(target), modes)
                nets = {port.casefold(): net for port, net in zip(formals, associations)
                        if net.casefold() != 'open'}
            elif '(' not in port_map:
                for entry in associations:
                    port, sep, net = map(str.strip, entry.partition('=>'))
                    if sep and simple_net.fullmatch(port) and simple_net.fullmatch(net) and net.casefold() != 'open':
                        nets[port.casefold()] = net
            child_path = f'{path}.{instance}' if path else instance
            walk(target, child_path, nets, architecture, (*ancestors, entity.casefold()))

    walk(top)
    return design


def _sv(sources, top, includes, defines, source_root):
    from pyslang import ast
    # Use Slang's driver so includes and preprocessor definitions are honored.
    from pyslang.driver import Driver, CommandLineOptions
    driver=Driver(); driver.addStandardArgs()
    args=['slang','--top',top,*[f'-I{x}' for x in includes],*[f'-D{k}={v}' for k,v in defines.items()],*map(str,sources)]
    if not driver.parseCommandLine(shlex.join(args), CommandLineOptions()) or not driver.processOptions() or not driver.parseAllSources():
        raise RuntimeError('Slang could not parse project options/sources')
    comp=driver.createCompilation(); root=comp.getRoot(); result={}
    design = []

    def direct_net(expr):
        if isinstance(expr, ast.AssignmentExpression):
            expr = expr.left
        if isinstance(expr, ast.NamedValueExpression):
            return expr.symbol.name
        return None

    def walk_instance(inst, path):
        bindings = {}
        for connection in inst.portConnections:
            net = direct_net(connection.expression)
            if net is not None:
                bindings[connection.port.name] = net
        ports = {port.name: direction(port) for port in inst.body.portList}
        filename = driver.sourceManager.getFileName(inst.definition.location)
        item = {'path': path, 'type': inst.definition.name,
                'file': _relative_source(filename, source_root), 'ports': ports, 'bindings': bindings, 'logic': []}
        design.append(item)
        for member in inst.body:
            if isinstance(member, ast.InstanceSymbol):
                child = f'{path}.{member.name}' if path else member.name
                walk_instance(member, child)
            if isinstance(member, ast.ContinuousAssignSymbol):
                expr = member.assignment
                lhs = direct_net(expr.left)
                rhs = expr.right
                if lhs and isinstance(rhs, ast.UnaryExpression) and rhs.op.name in ('BitwiseNot', 'LogicalNot'):
                    operand = direct_net(rhs.operand)
                    if operand:
                        item['logic'].append(f'{operand} ──▷○── {lhs}')
            if isinstance(member, ast.PrimitiveInstanceSymbol):
                primitive = member.primitiveType.name
                nets = [direct_net(expr) for expr in member.portConnections]
                if primitive in ('pullup', 'pulldown'):
                    rail = '↑ pull-up' if primitive == 'pullup' else '↓ pull-down'
                    item['logic'].extend(f'{rail} ── {net}' for net in nets if net)
                if primitive == 'not' and nets and nets[-1]:
                    item['logic'].extend(f'{nets[-1]} ──▷○── {net}' for net in nets[:-1] if net)

    def direction(port):
        key = getattr(port.direction, 'name', str(port.direction).split('.')[-1]).lower()
        return {'in':'input','out':'output','inout':'inout','ref':'ref'}.get(key,'unknown')
    def width(obj):
        try: return int(obj.type.bitWidth) or None
        except Exception: return None
    def walk(body, prefix=''):
        for p in (body.portList if hasattr(body,'portList') else body.getPortList()):
            name=prefix+p.name
            result[name]={'direction':direction(p) if not prefix else 'internal','declared':True,'width':width(p)}
        for member in body:
            kind=type(member).__name__
            name=prefix+getattr(member,'name','')
            if kind=='InstanceSymbol' and member.name:
                walk(member.body,name+'.')
            elif kind in ('VariableSymbol','NetSymbol') and member.name:
                result.setdefault(name,{'direction':'internal','declared':True,'width':width(member)})
    for inst in root.topInstances:
        if inst.name==top:
            walk(inst.body)
            try:
                walk_instance(inst, '')
            except Exception:
                design.clear()
    if not result: raise RuntimeError('Slang returned no declarations for requested top')
    return result, design

def discover(spec, sources, includes, cwd, *, source_root=None, library='top'):
    design = []
    try:
        if spec['backend'] == 'ghdl':
            meta = _vhdl(sources, spec['top'], cwd, spec['build_args'])
        elif spec['backend'] == 'nvc':
            meta = _nvc(spec['top'], cwd, spec['build_args'], library)
        else:
            meta, design = _sv(sources, spec['top'], includes, spec['defines'], source_root)
        warning='' if meta else 'Static metadata returned no ports.'
    except Exception as e:
        meta={}; warning=f'Static metadata unavailable: {e}. Unknown directions require an explicit override.'
    for n,d in spec['directions'].items(): meta.setdefault(n,{}).update(direction=d,declared=True)
    if spec['backend'] == 'nvc':
        try:
            design = _nvc_design(spec['top'], cwd, spec['build_args'], library, sources, source_root)
        except (OSError, subprocess.SubprocessError, ValueError):
            pass
    return meta, warning, design

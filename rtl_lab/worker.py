"""Resident cocotb test. Socket receive blocks simulation time, not UI process."""
import json
import os
import socket
import cocotb
from cocotb.handle import LogicObject, LogicArrayObject, IntegerObject, HierarchyObject, HierarchyArrayObject
from cocotb.triggers import Timer, ReadOnly
from .backend import VHDL_BACKENDS
from .triggers import matching_edges

@cocotb.test()
async def resident(dut):
    spec=json.loads(os.environ['RTL_LAB_WORKER_SPEC'])
    sock=socket.create_connection(('127.0.0.1',spec['port']),timeout=30); sock.settimeout(None)
    stream=sock.makefile('rwb')
    def send(d):
        stream.write(json.dumps(d,separators=(',',':')).encode()+b'\n'); stream.flush()
    def receive():
        line=stream.readline()
        return json.loads(line) if line else {'op':'close'}
    handles={}; signals={}; warnings=[spec['metadata_warning']] if spec.get('metadata_warning') else []
    def walk(obj,prefix=''):
        try: children=list(obj)
        except Exception as e: warnings.append(f'{prefix}: {e}'); return
        for h in children:
            if isinstance(obj,HierarchyArrayObject):
                leaf=h._name.rsplit('.',1)[-1]
                name=prefix.rstrip('.')+('' if leaf.startswith('[') else '.')+leaf
            else: name=prefix+h._name
            if isinstance(h,(HierarchyObject,HierarchyArrayObject)):
                walk(h,name+'.'); continue
            if isinstance(h,(LogicObject,LogicArrayObject,IntegerObject)):
                kind='integer' if isinstance(h,IntegerObject) else 'logic'
                width=32 if kind=='integer' else (1 if isinstance(h,LogicObject) else len(h))
                handles[name]=h; signals[name]={'width':width,'kind':kind,'visible':True,'direction':'unknown'}
    walk(dut)
    for n,m in spec['metadata'].items():
        # VHDL basic identifiers are case insensitive.
        actual=next((k for k in handles if k.lower()==n.lower()),n) if spec['backend'] in VHDL_BACKENDS else n
        if actual in signals:
            signals[actual].update({k:v for k,v in m.items() if k!='width'})
        else: signals[actual]={'kind':'logic','visible':False,'width':None,**m}
    for n,m in signals.items():
        if m['direction']=='unknown' and '.' in n: m['direction']='internal'
        m['writable']=m['visible'] and m['direction'] in ('input','inout')
    def snapshot():
        vals={}
        for n,h in handles.items():
            try: vals[n]=str(h.value)
            except Exception: pass
        return vals
    def drive(name,value):
        h=handles[name]; m=signals[name]
        if not m['writable']: raise ValueError(f'{name}: not a known input/inout')
        h.value=value if m['kind']=='logic' else int(value)
    tick_ps=spec['tick_ps']
    try:
        await ReadOnly()
        current=snapshot(); tick=0; pending={}; periodic={}
        send({'ok':True,'token':spec['token'],'signals':signals,'values':current,'warnings':warnings,'hierarchy':spec.get('hierarchy', []),'time':tick})
        while True:
            cmd=receive(); op=cmd['op']
            try:
                if op=='close': send({'ok':True}); return
                if op in ('set','periodic','stop'):
                    n=cmd['name']
                    if n not in signals or not signals[n]['writable']: raise ValueError(f'{n}: not a visible input/inout')
                    if op=='set': periodic.pop(n,None); pending[n]=cmd['value']
                    elif op=='stop': periodic.pop(n,None); pending.pop(n,None)
                    else:
                        periodic[n]={'next':tick+1+cmd['half'],'half':cmd['half'],'low':cmd['low'],'high':cmd['high'],'is_high':False}
                        pending[n]=cmd['low']
                    send({'ok':True,'time':tick}); continue
                if op!='run': raise ValueError(f'unknown worker operation {op}')
                changes=[]; break_on=cmd.get('break_on', {})
                for _ in range(cmd['ticks']):
                    # Leave read-only phase; apply writes at the next tick, then sample
                    # once all HDL delta cycles for that time slot have settled.
                    await Timer(tick_ps,unit='ps'); tick+=1
                    for n,p in periodic.items():
                        if tick==p['next']:
                            p['is_high']=not p['is_high']; p['next']+=p['half']
                            pending[n]=p['high'] if p['is_high'] else p['low']
                    for n,v in pending.items(): drive(n,v)
                    pending.clear()
                    await ReadOnly()
                    values=snapshot(); diff={n:v for n,v in values.items() if current.get(n)!=v}
                    if diff: changes.append([tick,diff])
                    stop = break_on and next(matching_edges(break_on, current, diff), None)
                    current=values
                    if stop: break
                send({'ok':True,'time':tick,'changes':changes,'values':current})
            except Exception as e:
                send({'ok':False,'error':str(e),'time':tick})
                if op=='run': raise  # partially advanced state cannot be trusted
    finally:
        stream.close(); sock.close()

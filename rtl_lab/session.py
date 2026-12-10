"""Public API: event-sourced simulation sessions and portable bundles."""
import copy
import hashlib
import importlib.metadata
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import uuid
import zipfile
from dataclasses import asdict, dataclass, field
from pathlib import Path, PurePosixPath
from datetime import datetime, timezone
from fractions import Fraction
from math import gcd, lcm
from .backend import NativeBackend, BackendError, SIMULATOR_EXECUTABLES, VHDL_BACKENDS
from .wave import Trace
from .triggers import is_trigger_signal, matching_edges

FORMAT=1
DEFAULT_RUNOUT = 5000
DIRECTIONS={'input','output','inout','internal','ref','unknown'}
ENV_KEYS=('LANG','LC_ALL','LC_CTYPE','TZ','PYTHONHASHSEED')
TOOL_ENV=('PATH','VERILATOR_ROOT','GHDL_PREFIX','CC','CXX','CFLAGS','CXXFLAGS','LDFLAGS','SDKROOT','MACOSX_DEPLOYMENT_TARGET','COCOTB_TRUST_INERTIAL_WRITES')

def _rel(name):
    p=PurePosixPath(name)
    if p.is_absolute() or '..' in p.parts or not p.parts or '\\' in str(name): raise ValueError(f'Not a safe project-relative path: {name}')
    return p.as_posix()

def _count(n, label='ticks', allow_zero=False):
    if not isinstance(n,int) or isinstance(n,bool) or n < (0 if allow_zero else 1): raise ValueError(f'{label} must be an integer >= {0 if allow_zero else 1}')
    return n

@dataclass
class Project:
    sources: list
    top: str
    backend: str='icarus'
    tick_ps: int=1000
    seed: int=1
    includes: list=field(default_factory=list)
    assets: list=field(default_factory=list)
    defines: dict=field(default_factory=dict)
    parameters: dict=field(default_factory=dict)
    build_args: list=field(default_factory=list)
    test_args: list=field(default_factory=list)
    plusargs: list=field(default_factory=list)
    directions: dict=field(default_factory=dict)
    environment: dict=field(default_factory=lambda:{k:os.environ[k] for k in ENV_KEYS if k in os.environ})
    native_waves: bool=False

    def __post_init__(self):
        self.sources=[_rel(p) for p in self.sources]; self.assets=[_rel(p) for p in self.assets]
        self.includes=[_rel(p) if str(p)!='.' else '.' for p in self.includes]
        if not self.sources or not self.top: raise ValueError('Sources and top are required')
        if self.backend not in SIMULATOR_EXECUTABLES: raise ValueError('Unsupported backend')
        _count(self.tick_ps,'tick_ps'); _count(self.seed,'seed',True)
        if set(self.directions.values())-DIRECTIONS: raise ValueError('Invalid direction override')
        if any(k.startswith(('RTL_LAB_','COCOTB_')) or k in ('GUI','WAVES','PYTHONPATH') for k in self.environment): raise ValueError('Reserved worker environment variable')
        if self.backend in VHDL_BACKENDS and (self.includes or self.defines):
            raise ValueError(f'{self.backend.upper()} does not accept SV includes/defines')
        if not all(isinstance(k,str) and isinstance(v,str) for k,v in self.environment.items()): raise ValueError('Environment must contain strings')

    @classmethod
    def from_files(cls, source, *, root=None, top=None, backend=None, **kwargs):
        paths=[Path(source)] if isinstance(source,(str,Path)) else [Path(p) for p in source]
        root=Path(root).resolve() if root else paths[0].resolve().parent
        rels=[p.resolve().relative_to(root).as_posix() for p in paths]
        if backend is None:
            backend = 'icarus'
            if paths[0].suffix.lower() in ('.vhd', '.vhdl'):
                search_path = (kwargs.get('environment') or {}).get('PATH')
                backend = next((name for name in VHDL_BACKENDS if shutil.which(name, path=search_path)), 'ghdl')
        return cls(rels,top or paths[0].stem,backend,**kwargs),root

    def snapshot(self, root):
        root=Path(root).resolve(); files={}
        def add(rel):
            p=(root/rel).resolve(); p.relative_to(root)
            files[rel]=p.read_bytes()
        for n in [*self.sources,*self.assets]: add(n)
        # Include trees are restricted to recognized HDL headers/sources; explicit
        # assets capture ROM files and other non-HDL input resources.
        for inc in self.includes:
            folder=(root/inc).resolve(); folder.relative_to(root)
            if not folder.is_dir(): raise ValueError(f'Missing include directory: {inc}')
            for p in sorted(folder.rglob('*')):
                if p.is_file() and p.suffix.lower() in ('.v','.vh','.sv','.svh','.inc'):
                    add(p.relative_to(root).as_posix())
        # Common same-directory include headers without accidentally compiling them.
        if self.backend not in VHDL_BACKENDS:
            for source in self.sources:
                for p in sorted((root/source).parent.iterdir()):
                    if p.is_file() and p.suffix.lower() in ('.vh','.svh','.inc'):
                        add(p.relative_to(root).as_posix())
        return files

@dataclass(frozen=True)
class Cursor:
    index: int=0     # number of fully executed commands
    offset: int=0    # ticks executed inside next run command


def fingerprint(files): return {n:hashlib.sha256(b).hexdigest() for n,b in sorted(files.items())}

def provenance(project):
    result={'platform':platform.platform(),'python':sys.version.split()[0],'environment':{k:os.environ[k] for k in TOOL_ENV if k in os.environ},'tools':{}}
    for name in ('cocotb','pyslang','prompt-toolkit'):
        try: result['tools'][name]=importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError: pass
    exe=SIMULATOR_EXECUTABLES[project.backend]
    for name,args in [(exe,['-V'] if exe=='iverilog' else ['--version'])]+([('vvp',['-V'])] if exe=='iverilog' else []):
        try:
            p=subprocess.run([name,*args],capture_output=True,text=True,timeout=5,env={**os.environ,**project.environment}); result['tools'][name]=(p.stdout+'\n'+p.stderr).strip()
        except (OSError,subprocess.TimeoutExpired): result['tools'][name]='unavailable'
    return result

@dataclass
class TriggerState:
    rules: dict = field(default_factory=dict)
    active: dict = field(default_factory=dict)
    remaining: int = 0
    until: dict | None = None


class Session:
    """One resident simulator. Journal is authoritative, waveform is derived.

    All time is integral ticks. A set/periodic command stages a write for the
    following tick. Undo/seek recreate a simulator and replay the desired prefix.
    Not thread-safe: serialize public API calls.
    """
    def __init__(self, project, files, *, backend_factory=NativeBackend, timeout=120, root=None, _journal=None, _cursor=None):
        self.project=copy.deepcopy(project); self.files={_rel(k):bytes(v) for k,v in files.items()}; self.root=Path(root) if root else None
        for p in self.project.sources+self.project.assets:
            if p not in self.files: raise ValueError(f'Missing project file {p}')
        self._factory=backend_factory; self.timeout=timeout; self.backend=None
        self.journal=copy.deepcopy(_journal) if _journal is not None else []; self.cursor=Cursor(); self.trace=Trace(); self.audit=[]; self.warnings=[]; self.last_error=''; self.view={}
        self.provenance=provenance(self.project); self.saved_provenance=None
        self.branch_dir = (self.root or Path.cwd()) / 'branches'
        self.invocation = None
        self._nav_back = []
        self._nav_forward = []
        self._tip_trace = None
        self._replace(self.project,self.files,_cursor or Cursor())

    @classmethod
    def load(cls, source, *, root=None, top=None, backend=None, timeout=120, backend_factory=NativeBackend, **kwargs):
        project,root=Project.from_files(source,root=root,top=top,backend=backend,**kwargs)
        return cls(project,project.snapshot(root),root=root,timeout=timeout,backend_factory=backend_factory)

    @property
    def time(self): return self.trace.end
    @property
    def signals(self): return self.trace.signals
    @property
    def values(self): return {n:self.trace.value(n,self.time) for n in self.signals}
    @property
    def can_redo(self): return self.cursor.index<len(self.journal)

    def record_audit(self, op, **details):
        self.audit.append({'op': op, 'at': datetime.now(timezone.utc).isoformat(),
                           'tick': self.time, **details})

    def _normalize(self,name,value):
        m=self.signals.get(name)
        if not m or not m.get('writable'): raise ValueError(f'{name}: not a visible input/inout; inspect signals or configure directions')
        if isinstance(value,str):
            s=value.strip().replace('_',''); lower=s.lower()
            if lower.startswith(('0x','0b','0o')): value=int(s,0)
            elif lower.isdecimal() or (lower.startswith('-') and lower[1:].isdecimal()): value=int(s,10)
            elif s and all(c in '01XZUWLH-' for c in s.upper()): value=s.upper()
            else: raise ValueError(f'Invalid signal value {value!r}')
        if m['kind']=='integer':
            if not isinstance(value,int): raise ValueError('Integer handle requires an integer')
            return str(value)
        width=m['width']
        if isinstance(value,int):
            if not 0<=value<(1<<width): raise ValueError(f'Value does not fit unsigned {width} bits')
            return format(value,f'0{width}b')
        if not isinstance(value,str) or len(value)!=width: raise ValueError(f'Expected exactly {width} logic characters')
        return value

    def _start(self,project,files):
        b=self._factory(asdict(project),files,timeout=self.timeout)
        tr=Trace(b.initial['signals']); tr.append(0,b.initial['values']); return b,tr,list(b.initial.get('warnings',[]))

    @staticmethod
    def _apply(b, tr, trigger_state, cmd, *, live=False):
        op = cmd['op']
        if op.startswith('trigger_'):
            name = cmd['name']
            if op == 'trigger_add':
                rule = cmd['rule']
                meta = tr.signals.get(rule['signal'], {})
                if not is_trigger_signal(meta):
                    raise ValueError('Triggers require a visible single-bit logic signal')
                trigger_state.rules[name] = rule
                if name not in tr.trigger_names:
                    tr.trigger_names.append(name)
            elif op == 'trigger_remove':
                trigger_state.rules.pop(name)
                if not any(event['name'] == name for event in tr.events):
                    tr.trigger_names.remove(name)
            trigger_state.active.pop(name, None)
            return {}
        if op != 'run':
            return b.request(cmd)

        until = cmd.get('until')
        watch_target = until is not None and 'watch' in until
        watch = until['watch'] if watch_target else None
        break_on = {
            name: rule for name, rule in trigger_state.rules.items()
            if live and (rule['action'] == 'pause' or watch_target and watch in (None, name))
        }
        request = {'op': 'run', 'ticks': cmd['ticks']}
        if break_on and not getattr(b, 'supports_edge_breaks', False):
            # Backends without native edge breaks can still advance one tick at a time.
            changes = []
            previous = {rule['signal']: tr.value(rule['signal'], tr.end) for rule in break_on.values()}
            for _ in range(cmd['ticks']):
                result = b.request({'op': 'run', 'ticks': 1})
                changes.extend(result['changes'])
                if next(matching_edges(break_on, previous, result['values']), None):
                    break
                previous = result['values']
            result['changes'] = changes
        else:
            if break_on:
                request['break_on'] = break_on
            result = b.request(request)

        start = tr.end
        active = {}
        events = []
        previous = {rule['signal']: tr.value(rule['signal'], start)
                    for rule in trigger_state.rules.values()}
        for tick, diff in result['changes']:
            for name, rule, edge in matching_edges(trigger_state.rules, previous, diff):
                event = {'name': name, 'signal': rule['signal'], 'edge': edge,
                         'action': rule['action'], 'tick': tick}
                active[name] = event
                events.append(event)
            if previous:
                previous.update((name, value) for name, value in diff.items() if name in previous)
            tr.append(tick, diff)
        tr.append(result['time'],result['values'])
        tr.events.extend(events)
        paused = [event for event in events if event['action'] == 'pause' and event['tick'] == tr.end]
        trigger_state.active = active
        watch_hits = [event for event in events if watch_target and watch in (None, event['name'])
                      and event['tick'] == tr.end]
        reached_checkpoint = until is not None and until.get('checkpoint') == tr.end
        reached_target = bool(watch_hits) or reached_checkpoint
        trigger_state.remaining = (
            cmd.get('requested', cmd['ticks']) - (tr.end - start) if paused and not reached_target else 0
        )
        trigger_state.until = until if trigger_state.remaining else None
        if events:
            result.update(events=events, paused=paused, remaining=trigger_state.remaining)
        if until is not None:
            reason = 'watch' if watch_hits else 'checkpoint' if reached_checkpoint else 'pause' if paused else 'runout'
            result.update(reason=reason, watch_hits=watch_hits)
        return result

    def _prefix(self,cursor):
        out=copy.deepcopy(self.journal[:cursor.index])
        if cursor.offset: out.append({'op':'run','ticks':cursor.offset})
        return out

    def _validate_cursor(self,c):
        _count(c.index,'command index',True); _count(c.offset,'partial ticks',True)
        if c.index>len(self.journal): raise ValueError('Cursor beyond journal')
        if c.offset:
            if c.index==len(self.journal) or self.journal[c.index]['op']!='run' or c.offset>=self.journal[c.index]['ticks']: raise ValueError('Invalid partial-run cursor')

    def _simulate(self,project,files,cursor):
        self._validate_cursor(cursor)
        b=None
        try:
            b,tr,warnings=self._start(project,files)
            triggers = TriggerState()
            for cmd in self._prefix(cursor): self._apply(b,tr,triggers,cmd)
        except BaseException as e:
            if b: b.close(graceful=False)
            self.last_error=str(e); raise
        return b, tr, triggers, warnings

    def _replace(self,project,files,cursor):
        b, tr, triggers, warnings = self._simulate(project, files, cursor)
        old=self.backend; self.backend=b; self.trace=tr; self.cursor=cursor; self.warnings=warnings
        self.project=copy.deepcopy(project); self.files=dict(files); self.triggers=triggers
        self.hierarchy = b.initial.get('hierarchy', [])
        if old: old.close()

    def _record(self,cmd):
        if self.backend is None: raise BackendError('Simulator unavailable; use replay to recover')
        branch = self._archive_branch(cmd) if self.can_redo else None
        start = self.time
        try: r=self._apply(self.backend,self.trace,self.triggers,cmd,live=True)
        except BaseException as e:
            self.last_error=str(e)
            # Keep committed history intact. Recover only from journal, never from
            # an uncertain native process state after an interrupted command.
            self.backend.close(graceful=False); self.backend=None
            raise
        if cmd['op'] == 'run' and self.time - start < cmd['ticks']:
            cmd = {**cmd, 'requested': cmd['ticks'], 'ticks': self.time - start}
        if branch:
            self._note_branch(branch, start)
        self.journal = self._prefix(self.cursor) + [copy.deepcopy(cmd)]
        self.cursor = Cursor(len(self.journal))
        self.record_audit(cmd['op'], **{k:v for k,v in cmd.items() if k != 'op'})
        for event in r.get('events', []):
            self.record_audit('trigger_hit', **event)
        self._reset_navigation()
        return r

    def set(self,name,value):
        return self._record({'op':'set','name':name,'value':self._normalize(name,value)})
    def set_bits(self,name,bits):
        # Explicit bitstring avoids interpreting '1010' as decimal 1010.
        bits=bits.replace('_','').upper(); m=self.signals.get(name,{})
        if not m.get('writable') or m.get('kind')!='logic' or len(bits)!=m.get('width') or any(c not in '01XZUWLH-' for c in bits): raise ValueError('Invalid logic bitstring or signal')
        return self._record({'op':'set','name':name,'value':bits})
    def periodic(self,name,half_period,low=0,high=1):
        return self._record({'op':'periodic','name':name,'half':_count(half_period,'half-period'),'low':self._normalize(name,low),'high':self._normalize(name,high)})
    set_periodic=periodic
    def stop(self,name):
        if not self.signals.get(name,{}).get('writable'): raise ValueError(f'{name}: not a visible input/inout')
        return self._record({'op':'stop','name':name})
    def run(self,ticks=1): return self._record({'op':'run','ticks':_count(ticks)})
    step=run

    def run_until(self, *, checkpoint=None, watch=None, runout=DEFAULT_RUNOUT):
        """Advance within runout ticks to an absolute tick or a named/new watch hit."""
        limit = _count(runout, 'runout')
        if checkpoint is not None:
            if watch is not None:
                raise ValueError('Choose a checkpoint or a watch')
            _count(checkpoint, 'checkpoint', allow_zero=True)
            if checkpoint < self.time:
                raise ValueError(f'Checkpoint {checkpoint} is before the current tick {self.time}')
            if checkpoint == self.time:
                return {'time': self.time, 'reason': 'checkpoint', 'watch_hits': []}
            until = {'checkpoint': checkpoint}
            limit = min(limit, checkpoint - self.time)
        else:
            if watch is not None and watch not in self.triggers.rules:
                raise ValueError(f'No watch named {watch!r}; use trigger status')
            if not self.triggers.rules:
                raise ValueError('No watches configured; use trigger add before run until watch')
            until = {'watch': watch}
        return self._record({'op': 'run', 'ticks': limit, 'until': until, 'runout': runout})

    def _schedule(self, name, start, action, *, duration=None, end=None):
        _count(start, 'start tick', allow_zero=True)
        if start <= self.time:
            raise ValueError(f'Event start must be after the current tick {self.time}')
        if duration is not None:
            if end is not None:
                raise ValueError('Specify duration or end tick')
            end = start + _count(duration, 'duration') - 1
        if end is not None:
            _count(end, 'end tick', allow_zero=True)
            if end < start:
                raise ValueError('Event end must be at or after its start')
        elif action['op'] != 'periodic':
            raise ValueError('Set events require a duration or an end tick')
        self._record({'op': 'schedule', 'name': name, 'start': start, 'end': end, 'action': action})
        return start, end

    def schedule_set(self, name, value, *, start, duration=None, end=None):
        action = {'op': 'set', 'value': self._normalize(name, value)}
        return self._schedule(name, start, action, duration=duration, end=end)

    def schedule_random(self, name, source, values, *, start, duration=None, end=None):
        """Schedule independent, seeded samples from choices or an integer range."""
        source = source.lower()
        values = list(values)
        if not values:
            raise ValueError('Random value sources need at least one value')

        def integer(token):
            token = str(token).replace('_', '')
            base = 0 if token.lower().lstrip('+-').startswith(('0x', '0b', '0o')) else 10
            try:
                return int(token, base)
            except ValueError:
                raise ValueError(f'{token!r} must be an integer for {source.upper()}') from None

        action = {'op': 'random'}
        if source == 'random_ranges':
            if len(values) != 2:
                raise ValueError('Use RANDOM_RANGES LOW HIGH')
            low, high = map(integer, values)
            if low > high:
                raise ValueError('Random range LOW must be at or below HIGH')
            self._normalize(name, low)
            self._normalize(name, high)
            meta = self.signals[name]
            action.update(low=low, high=high, width=meta['width'] if meta['kind'] == 'logic' else None)
        elif source == 'random_values':
            action['values'] = [self._normalize(name, integer(token)) for token in values]
        elif source == 'random':
            entries = [str(token).rpartition(':') for token in values]
            if any(separator for _, separator, _ in entries):
                if not all(separator for _, separator, _ in entries):
                    raise ValueError('Specify weights for every RANDOM choice or omit all weights')
                try:
                    weights = [Fraction(weight) for _, _, weight in entries]
                except (ValueError, ZeroDivisionError):
                    raise ValueError('Random weights must be nonnegative percentages') from None
                if any(weight < 0 for weight in weights) or not 0 < sum(weights) <= 100:
                    raise ValueError('Random weights must be nonnegative and total more than 0 and at most 100')
                scale = lcm(*(weight.denominator for weight in weights))
                counts = [int(weight * scale) for weight in weights]
                divisor = gcd(*counts)
                action['weights'] = [count // divisor for count in counts]
                values = [value for value, _, _ in entries]
            meta = self.signals.get(name, {})
            if meta.get('kind') == 'logic':
                # A named line state applies to all bits. Full mixed-state
                # vectors can still be supplied when they match the bus width.
                values = [token * meta['width'] if len(token) == 1 and token in 'XZUWLH-' else token
                          for token in (str(value).upper() for value in values)]
            action['values'] = [self._normalize(name, token) for token in values]
        else:
            raise ValueError('Use RANDOM, RANDOM_VALUES, or RANDOM_RANGES')
        return self._schedule(name, start, action, duration=duration, end=end)

    def schedule_periodic(self, name, half_period, high, low, *, start, duration=None, end=None):
        action = {'op': 'periodic', 'half': _count(half_period, 'half-period'),
                  'high': self._normalize(name, high), 'low': self._normalize(name, low), 'high_first': True}
        return self._schedule(name, start, action, duration=duration, end=end)

    def add_trigger(self, signal, edge, action, name=None):
        meta = self.signals.get(signal, {})
        if not is_trigger_signal(meta):
            raise ValueError('Triggers require a visible single-bit logic signal')
        if edge not in ('rise', 'fall', 'both') or action not in ('log', 'pause'):
            raise ValueError('Use edge rise|fall|both and action log|pause')
        name = signal if name is None else name
        if not name or not name.isprintable() or not name.strip():
            raise ValueError('Trigger name must be printable and nonempty')
        return self._record({'op': 'trigger_add', 'name': name,
                             'rule': {'signal': signal, 'edge': edge, 'action': action}})

    def clear_trigger(self, name):
        if name not in self.triggers.rules:
            raise KeyError(name)
        return self._record({'op': 'trigger_clear', 'name': name})

    def remove_trigger(self, name):
        if name not in self.triggers.rules:
            raise KeyError(name)
        return self._record({'op': 'trigger_remove', 'name': name})

    def continue_run(self):
        if not self.triggers.remaining:
            raise ValueError('No paused run has ticks remaining')
        if self.triggers.until is not None:
            return self.run_until(runout=self.triggers.remaining, **self.triggers.until)
        return self.run(self.triggers.remaining)

    def get(self,name):
        if name not in self.signals: raise KeyError(name)
        return self.trace.value(name,self.time)
    def _reset_navigation(self):
        self._nav_back.clear()
        self._nav_forward.clear()
        self._tip_trace = None

    def _move(self, cursor):
        if cursor != self.cursor:
            tip = self.trace if not self.can_redo else self._tip_trace
            self._replace(self.project, self.files, cursor)
            self._tip_trace = tip if self.can_redo else None
        return cursor

    def seek(self, index, offset=0):
        cursor = Cursor(index, offset)
        previous = self.cursor
        self._move(cursor)
        if cursor != previous:
            self._nav_back.append(previous)
            self._nav_forward.clear()
        self.record_audit('seek', cursor=asdict(cursor), previous=asdict(previous))
        return cursor

    def seek_time(self,tick):
        _count(tick,'time',True); elapsed=0; idx=0
        # Latest journal boundary at a given tick, including zero-time actions.
        for i,cmd in enumerate(self.journal):
            if cmd['op']=='run':
                n=cmd['ticks']
                if elapsed+n>tick:
                    return self.seek(i,tick-elapsed)
                elapsed+=n
            idx=i+1
        if tick!=elapsed: raise ValueError('Time beyond journal')
        return self.seek(idx)

    def undo(self, steps=1):
        _count(steps, 'steps')
        target, back, forward = self.cursor, self._nav_back.copy(), self._nav_forward.copy()
        for _ in range(steps):
            if back:
                forward.append(target)
                target = back.pop()
            else:
                earlier = Cursor(max(0, target.index - (0 if target.offset else 1)))
                if earlier == target:
                    break
                if forward:
                    forward.append(target)
                target = earlier
        self._move(target)
        self._nav_back, self._nav_forward = back, forward
        self.record_audit('undo', cursor=asdict(target), steps=steps)
        return target

    def redo(self, steps=1):
        _count(steps, 'steps')
        target, back, forward = self.cursor, self._nav_back.copy(), self._nav_forward.copy()
        for _ in range(steps):
            if forward:
                back.append(target)
                target = forward.pop()
            else:
                later = Cursor(min(len(self.journal), target.index + 1))
                if later == target:
                    break
                back.clear()
                target = later
        self._move(target)
        self._nav_back, self._nav_forward = back, forward
        self.record_audit('redo', cursor=asdict(target), steps=steps)
        return target

    def rewind(self,ticks=1):
        _count(ticks); return self.seek_time(max(0,self.time-ticks))

    def replay(self,*,verify=True):
        expected=self.trace.as_dict(); self._replace(self.project,self.files,self.cursor)
        equal=self.trace.as_dict()==expected; self.record_audit('replay', matched=equal)
        if verify and not equal: raise RuntimeError('Replay diverged from recorded waveform; see current trace and provenance')
        return equal
    def rebuild(self,root=None):
        root=Path(root) if root is not None else self.root
        if root is None: raise ValueError('Rebuild requires a project source directory')
        files = self.project.snapshot(root)
        expected = self.trace.as_dict()
        branch = self._archive_branch({'op': 'rebuild', 'root': str(root)}) if self.can_redo and files != self.files else None
        self._replace(self.project, files, self.cursor)
        if branch:
            self._note_branch(branch, self.time)
            self.journal = self._prefix(self.cursor)
            self.cursor = Cursor(len(self.journal))
            self._reset_navigation()
        self.root = root
        self.provenance = provenance(self.project)
        equal = self.trace.as_dict() == expected
        self.record_audit('rebuild', hashes=fingerprint(files), matched=equal)
        return equal
    def export(self,path,*,start=0,end=None,names=None):
        return self.trace.export(path,tick_ps=self.project.tick_ps,start=start,end=end,names=names)
    def export_native(self,path):
        """Replay the active prefix in a disposable tracing-enabled worker.

        Produces the engine's own waveform, which can include events between
        lab sampling ticks. It does not modify the live session.
        """
        project=copy.deepcopy(self.project); project.native_waves=True
        b,tr,_=self._start(project,self.files)
        try:
            triggers = TriggerState()
            for cmd in self._prefix(self.cursor): self._apply(b,tr,triggers,cmd)
            if tr.as_dict()!=self.trace.as_dict(): raise RuntimeError('Native-trace replay diverged from recorded samples')
            return b.export_native(path,project.backend,project.top)
        finally: b.close()
    def _archive_branch(self, command):
        tip_cursor = Cursor(len(self.journal))
        tip_trace = self._tip_trace
        if tip_trace is None:
            backend, tip_trace, _, _ = self._simulate(self.project, self.files, tip_cursor)
            backend.close()
        now = datetime.now(timezone.utc)
        fork = {'at': now.isoformat(), 'cursor': asdict(self.cursor), 'tick': self.time,
                'command': command, 'tip_tick': tip_trace.end}
        self.branch_dir.mkdir(parents=True, exist_ok=True)
        stamp = now.strftime('%Y%m%dT%H%M%S.%fZ')
        path = self.branch_dir / f'{stamp}-tick-{self.time}-{uuid.uuid4().hex[:8]}.rtlrun'
        self._write_bundle(path, tip_cursor, tip_trace, branch=fork)
        return path.resolve()

    def _note_branch(self, path, tick):
        self.record_audit('branch', cursor=asdict(self.cursor), path=str(path), tick=tick,
                          discarded=copy.deepcopy(self.journal[self.cursor.index:]),
                          comment=f'Previous run archived to {path}')

    def save(self, path):
        return self._write_bundle(
            Path(path), self.cursor, self.trace,
            navigation={'back': [asdict(c) for c in self._nav_back],
                        'forward': [asdict(c) for c in self._nav_forward]},
            tip_trace=self._tip_trace.as_dict() if self._tip_trace is not None else None,
        )

    def _write_bundle(self, path, cursor, trace, **details):
        meta = {'format': FORMAT, 'project': asdict(self.project), 'hashes': fingerprint(self.files),
                'journal': self.journal, 'cursor': asdict(cursor), 'audit': self.audit,
                'trace': trace.as_dict(), 'provenance': self.provenance, 'view': self.view,
                'invocation': self.invocation, **details}
        # Atomic replacement in destination directory.
        with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as tmp: temp=Path(tmp.name)
        try:
            with zipfile.ZipFile(temp,'w',compression=zipfile.ZIP_DEFLATED) as z:
                z.writestr('run.json',json.dumps(meta,indent=2))
                for n,b in self.files.items(): z.writestr('sources/'+n,b)
            os.replace(temp,path)
        finally: temp.unlink(missing_ok=True)
        return path

    @classmethod
    def restore(cls,path,*,verify=True,backend_factory=NativeBackend,timeout=120):
        with zipfile.ZipFile(path) as z:
            m=json.loads(z.read('run.json'))
            if m['format']!=FORMAT: raise ValueError('Unsupported bundle format')
            files={_rel(n):z.read('sources/'+_rel(n)) for n in m['hashes']}
            if fingerprint(files)!=m['hashes']: raise ValueError('Bundle source hashes differ')
        s=cls(Project(**m['project']),files,backend_factory=backend_factory,timeout=timeout,_journal=m['journal'],_cursor=Cursor(**m['cursor']))
        try:
            s.audit=m.get('audit',[]); s.view=m.get('view',{}); s.saved_provenance=m['provenance']
            s.invocation = m.get('invocation')
            navigation = m.get('navigation', {})
            s._nav_back = [Cursor(**c) for c in navigation.get('back', [])]
            s._nav_forward = [Cursor(**c) for c in navigation.get('forward', [])]
            for cursor in s._nav_back + s._nav_forward:
                s._validate_cursor(cursor)
            if m.get('tip_trace') is not None:
                s._tip_trace = Trace.from_dict(m['tip_trace'])
            if verify and s.trace.as_dict()!=m['trace']: raise RuntimeError('Restored simulation differs from saved waveform')
            if s.provenance!=s.saved_provenance: s.warnings.append('Saved and current tool/environment provenance differ; check both before assuming reproducibility.')
            return s
        except BaseException:
            s.close(); raise
    @staticmethod
    def read_trace(path):
        with zipfile.ZipFile(path) as z: m=json.loads(z.read('run.json'))
        if m['format']!=FORMAT: raise ValueError('Unsupported bundle format')
        return Trace.from_dict(m['trace']),m['project']['tick_ps'],m.get('view',{})
    def close(self):
        if self.backend: self.backend.close(); self.backend=None
    def __enter__(self): return self
    def __exit__(self,*exc): self.close()

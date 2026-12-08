"""Simulator-independent, sparse, tick-sampled waveform storage."""
import csv
import json
from bisect import bisect_right
from dataclasses import dataclass, field
from pathlib import Path

@dataclass
class Trace:
    signals: dict = field(default_factory=dict)
    changes: dict = field(default_factory=dict)
    end: int = 0

    def append(self, tick, values):
        if tick < self.end:
            raise ValueError('non-monotonic trace')
        for name, value in values.items():
            seq = self.changes.setdefault(name, [])
            if not seq or seq[-1][1] != value:
                if seq and seq[-1][0] == tick:
                    seq[-1] = [tick, value]
                else:
                    seq.append([tick, value])
        self.end = tick

    def value(self, name, tick):
        seq = self.changes.get(name, [])
        i = bisect_right(seq, tick, key=lambda x: x[0]) - 1
        return seq[i][1] if i >= 0 else None

    def slice(self, start=0, end=None, names=None):
        end = self.end if end is None else end
        if not 0 <= start <= end <= self.end:
            raise ValueError('slice must be within recorded history')
        names = list(self.signals) if names is None else list(dict.fromkeys(names))
        for n in names:
            if n not in self.signals: raise KeyError(n)
        out = Trace({n: self.signals[n] for n in names}, end=end-start)
        for n in names:
            initial = self.value(n, start)
            seq = [[0, initial]] if initial is not None else []
            seq.extend([t-start, v] for t,v in self.changes.get(n, []) if start < t <= end)
            out.changes[n] = seq
        return out

    def as_dict(self):
        return {'signals': self.signals, 'changes': self.changes, 'end': self.end}

    @classmethod
    def from_dict(cls, d):
        return cls(d['signals'], d['changes'], d['end'])

    def export(self, path, *, tick_ps, start=0, end=None, names=None):
        path = Path(path); tr = self.slice(start, end, names)
        ext = path.suffix.lower()
        if ext == '.json':
            path.write_text(json.dumps({'origin_tick':start,'tick_ps':tick_ps,**tr.as_dict()},indent=2)+'\n')
        elif ext == '.csv':
            with path.open('w',newline='') as f:
                w = csv.writer(f); w.writerow(['tick','time_ps',*tr.signals])
                times = sorted({0,tr.end}|{t for seq in tr.changes.values() for t,_ in seq})
                for t in times:
                    w.writerow([start+t,(start+t)*tick_ps,*[tr.value(n,t) for n in tr.signals]])
        elif ext == '.vcd':
            # Export sampled logic only; preserve hierarchy using scopes. VHDL U/W/L/H/-
            # are mapped to x/x/0/1/x because VCD only has four logic states.
            with path.open('w') as f:
                f.write('$version rtl-lab sampled export $end\n$timescale 1ps $end\n$scope module rtl_lab $end\n')
                ids = {}; tree = {}
                for n,m in tr.signals.items():
                    width = m.get('width'); kind=m.get('kind')
                    if not width or kind not in ('logic','integer') or not tr.changes.get(n): continue
                    ident = f'v{len(ids)}'; ids[n]=(ident,width,kind)
                    parts=n.split('.'); node=tree
                    for p in parts[:-1]: node=node.setdefault(p,{})
                    node.setdefault(None,[]).append((parts[-1],ident,width))
                def safe(s): return ''.join(c if c.isalnum() or c in '_$[]' else '_' for c in s) or '_'
                def emit(node):
                    for name, ident, width in node.get(None,[]): f.write(f'$var wire {width} {ident} {safe(name)} $end\n')
                    for name, child in node.items():
                        if name is not None:
                            f.write(f'$scope module {safe(name)} $end\n'); emit(child); f.write('$upscope $end\n')
                emit(tree); f.write('$upscope $end\n$enddefinitions $end\n')
                by_time={}
                for n,(ident,width,kind) in ids.items():
                    for t,v in tr.changes[n]:
                        if kind=='integer': b=format(int(v) % (1<<width),f'0{width}b')
                        else: b=str(v).lower().translate(str.maketrans('uwlh-','xx01x'))
                        if not b or any(c not in '01xz' for c in b): b='x'*width
                        b=b[-width:].rjust(width,'0' if b[0] in '01' else b[0])
                        by_time.setdefault(t,[]).append(f'{b[-1]}{ident}' if width==1 else f'b{b} {ident}')
                for t in sorted(set(by_time)|{0,tr.end}):
                    f.write(f'#{t*tick_ps}\n'); f.writelines(line+'\n' for line in by_time.get(t,[]))
        else: raise ValueError('export extension must be .csv, .json or .vcd')
        return path

@dataclass
class Viewport:
    start: int = 0
    ticks_per_column: int = 1
    columns: int = 64
    speed: int = 1
    follow: bool = True

    def clamp(self, end):
        self.start = max(0,min(self.start,max(0,end-self.columns*self.ticks_per_column+1)))
    def tail(self, end):
        self.start=max(0,end-self.columns*self.ticks_per_column+1); self.follow=True
    def scroll(self, direction, end):
        self.follow=False; self.start += direction*self.speed*self.ticks_per_column; self.clamp(end)
    def zoom(self, factor, end):
        center=self.start+self.columns*self.ticks_per_column//2
        self.ticks_per_column=max(1,self.ticks_per_column*2 if factor>0 else self.ticks_per_column//2)
        if self.follow: self.tail(end)
        else: self.start=center-self.columns*self.ticks_per_column//2; self.clamp(end)
    def render(self, trace, names=None, tick_ps=1000):
        if self.follow: self.tail(trace.end)
        self.clamp(trace.end)
        names=list(trace.signals) if names is None else names
        out=[f'ticks {self.start}..{min(trace.end,self.start+self.columns*self.ticks_per_column-1)} / {trace.end} | {tick_ps} ps/tick | {self.ticks_per_column} ticks/column | scroll {self.speed}x',
             'Legend: _ low  ‾ high  x unknown  z high-Z  │ transition  = stable bus  · no sample']
        for n in names:
            if n not in trace.signals: continue
            m=trace.signals[n]; seq=trace.changes.get(n,[]); chars=[]
            for c in range(self.columns):
                a=self.start+c*self.ticks_per_column; b=min(trace.end,a+self.ticks_per_column-1)
                if a>trace.end: chars.append(' '); continue
                v=trace.value(n,a); i=bisect_right(seq,a,key=lambda x:x[0]); j=bisect_right(seq,b,key=lambda x:x[0]); edge=i<j or (a>0 and trace.value(n,a-1)!=v)
                if v is None: ch='·'
                elif edge: ch='│'
                elif m.get('width')==1 and m.get('kind')=='logic': ch={'0':'_','1':'‾','Z':'z','L':'_','H':'‾'}.get(str(v).upper(),'x')
                else: ch='='
                chars.append(ch)
            v=trace.value(n,trace.end)
            out.append(f'{n[:24]:24} {"".join(chars)}  {v if v is not None else "hidden"}')
        return '\n'.join(out)

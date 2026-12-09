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
    trigger_names: list = field(default_factory=list)
    events: list = field(default_factory=list)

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
        out.trigger_names = self.trigger_names.copy()
        out.events = [{**event, 'tick': event['tick'] - start} for event in self.events
                      if start <= event['tick'] <= end]
        return out

    def as_dict(self):
        data = {'signals': self.signals, 'changes': self.changes, 'end': self.end}
        if self.trigger_names:
            data.update(trigger_names=self.trigger_names, events=self.events)
        return data

    @classmethod
    def from_dict(cls, d):
        return cls(d['signals'], d['changes'], d['end'], d.get('trigger_names', []), d.get('events', []))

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

# ANSI palette names understood by prompt_toolkit; the trace itself stays unstyled.
HIGH = 'fg:ansigreen'
LOW = 'fg:ansired'
HIGH_Z = 'fg:ansiblue'
UNKNOWN = 'fg:ansiyellow'
BUS = 'fg:ansiwhite'
FORMATS = ('bin', 'hex', 'dec', 'signed', 'oct')


def normalize_format(fmt):
    fmt = str(fmt).lower()
    fmt = {'binary':'bin', 'bits':'bin', 'raw':'bin', 'hexadecimal':'hex',
           'decimal':'dec', 'unsigned':'dec', 'octal':'oct'}.get(fmt, fmt)
    if fmt not in FORMATS:
        raise ValueError('Format must be bin, hex, dec, signed or oct')
    return fmt


def scalar(meta):
    return meta.get('kind') == 'logic' and meta.get('width') == 1


def format_value(value, meta, fmt='bin'):
    """Presentation only. Never coerce an unknown/high-Z vector to a number."""
    if value is None:
        return 'hidden'
    raw = str(value)
    if scalar(meta):
        return raw
    fmt = normalize_format(fmt)
    width = meta.get('width')
    if not isinstance(width, int) or width < 1:
        return raw
    if meta.get('kind') == 'logic':
        if not raw or any(c not in '01' for c in raw):
            return raw
        if fmt == 'bin':
            return raw
        n = int(raw, 2)
    elif meta.get('kind') == 'integer':
        try:
            n = int(raw) % (1 << width)
        except ValueError:
            return raw
    else:
        return raw
    if fmt == 'bin': return format(n, f'0{width}b')
    if fmt == 'hex': return '0x' + format(n, f'0{(width+3)//4}X')
    if fmt == 'oct': return '0o' + format(n, f'0{(width+2)//3}o')
    if fmt == 'signed' and n & (1 << (width-1)): n -= 1 << width
    return str(n)


def logic_style(value):
    return {'1':HIGH, 'H':HIGH, '0':LOW, 'L':LOW, 'Z':HIGH_Z}.get(
        str(value).upper(), UNKNOWN if value is not None else '')


def plain_text(lines):
    return '\n'.join(''.join(text for _, text in line) for line in lines)


def formatted_text(lines):
    """Flatten styled rows for prompt_toolkit printing outside the full-screen UI."""
    out = []
    for i, line in enumerate(lines):
        if i: out.append(('', '\n'))
        out.extend(line)
    return out


@dataclass
class Viewport:
    start: int = 0
    ticks_per_column: int = 1
    columns: int = 64
    speed: int = 1
    follow: bool = True
    row_height: int = 1
    colors: bool = True
    bus_format: str = 'bin'
    heights: dict = field(default_factory=dict)
    formats: dict = field(default_factory=dict)
    columns_per_tick: int = 1
    ruler: bool = True
    major_grid: int | str = 'auto'
    minor_grid: int | str = 'auto'

    def __post_init__(self):
        self.row_height = self._height(self.row_height)
        self.bus_format = normalize_format(self.bus_format)
        self.heights = {str(n):self._height(h) for n,h in self.heights.items()}
        self.formats = {str(n):normalize_format(f) for n,f in self.formats.items()}
        if self.ticks_per_column < 1 or self.columns_per_tick < 1 or self.columns < 1:
            raise ValueError('Viewport scale and columns must be positive')
        if self.ticks_per_column > 1 and self.columns_per_tick > 1:
            raise ValueError('Use either ticks per column or columns per tick')
        self.major_grid = self.grid_interval(self.major_grid)
        self.minor_grid = self.grid_interval(self.minor_grid)

    @staticmethod
    def grid_interval(value):
        if value == 'auto':
            return value
        if value == 'off':
            return 0
        interval = int(value)
        if interval < 0:
            raise ValueError('Grid interval must be auto, off, or a positive number of ticks')
        return interval

    @staticmethod
    def _height(h):
        h = int(h)
        if not 1 <= h <= 8: raise ValueError('Row height must be 1 through 8')
        return h

    def set_height(self, height, name=None):
        if name is not None and height == 'default': self.heights.pop(name, None)
        elif name is None: self.row_height = self._height(height)
        else: self.heights[name] = self._height(height)

    def set_format(self, fmt, name=None):
        if name is not None and fmt == 'default': self.formats.pop(name, None)
        elif name is None: self.bus_format = normalize_format(fmt)
        else: self.formats[name] = normalize_format(fmt)

    @property
    def span(self):
        return ((self.columns+self.columns_per_tick-1)//self.columns_per_tick)*self.ticks_per_column

    def clamp(self, end):
        self.start = max(0,min(self.start,max(0,end-self.span+1)))
    def tail(self, end):
        self.start=max(0,end-self.span+1); self.follow=True
    def scroll(self, direction, end):
        self.follow=False; self.start += direction*self.speed*self.ticks_per_column; self.clamp(end)
    def zoom(self, factor, end):
        center=self.start+self.span//2
        if factor > 0:
            if self.columns_per_tick > 1: self.columns_per_tick=max(1,self.columns_per_tick//2)
            else: self.ticks_per_column*=2
        else:
            if self.ticks_per_column > 1: self.ticks_per_column=max(1,self.ticks_per_column//2)
            else: self.columns_per_tick=min(256,self.columns_per_tick*2)
        if self.follow: self.tail(end)
        else: self.start=center-self.span//2; self.clamp(end)

    def display_value(self, trace, name, tick):
        return format_value(trace.value(name,tick), trace.signals[name], self.formats.get(name,self.bus_format))

    def _current_width(self, trace, names):
        return max([len('CURRENT'), *[len(self.display_value(trace,n,trace.end))
                                      for n in names if n in trace.signals]])

    def fit_width(self, trace, names, width):
        # Keep the full latest value on the right; narrow terminals may scroll.
        right = self._current_width(trace, names)
        self.columns = max(8, width-24-1-2-right)

    def _cells(self, trace, name):
        seq = trace.changes.get(name, [])
        for c in range(self.columns):
            a = self._column_tick(c)
            if a > trace.end:
                yield None, False, False, False
                continue
            b = min(trace.end,a+self.ticks_per_column-1)
            v = trace.value(name,a)
            i = bisect_right(seq,a,key=lambda x:x[0]); j = bisect_right(seq,b,key=lambda x:x[0])
            # Expanded ticks have an edge only at their first character.
            edge = c%self.columns_per_tick == 0 and a>0 and trace.value(name,a-1)!=v
            mixed = i<j  # One or more transitions hidden inside a zoomed-out column.
            yield v, edge or mixed, mixed, True

    def _column_tick(self, column):
        return self.start + (column // self.columns_per_tick) * self.ticks_per_column

    def _ruler_lines(self, end):
        # Choose a decimal tick interval that leaves room for labels at this scale.
        spacing = max(8, len(str(end)) + 1)
        minimum = (spacing * self.ticks_per_column + self.columns_per_tick - 1) // self.columns_per_tick
        magnitude = 10 ** (len(str(minimum)) - 1)
        interval = next(n * magnitude for n in (1, 2, 5, 10) if n * magnitude >= minimum)
        major = interval if self.major_grid == 'auto' else self.major_grid
        minor = max(1, interval // 5) if self.minor_grid == 'auto' else self.minor_grid

        labels = [' '] * self.columns
        marks = []
        backgrounds = []
        for column in range(self.columns):
            start = self._column_tick(column)
            stop = min(end + 1, start + self.ticks_per_column)
            tick = start + (-start % interval)
            style, mark = '', ' '
            if column % self.columns_per_tick == 0 and start < stop:
                if major and start + (-start % major) < stop:
                    style, mark = 'bg:#344053', '┬'
                elif minor and start + (-start % minor) < stop:
                    style, mark = 'bg:#252c38', '╷'
                if tick < stop:
                    mark = '┬'
                    label = str(tick)
                    if column + len(label) <= self.columns:
                        labels[column:column + len(label)] = label
            marks.append((style, mark))
            backgrounds.append(style)
        lines = [[('', f'{"TICK":24} {"".join(labels)}')], [('', ' ' * 25), *marks]]
        return lines, backgrounds

    def render_lines(self, trace, names=None, tick_ps=1000, *, row_signals=None):
        """Rows of (style, text) fragments, usable by prompt_toolkit or plain CLI."""
        if self.follow: self.tail(trace.end)
        self.clamp(trace.end)
        names = list(trace.signals) if names is None else list(names)
        names = [n for n in names if n in trace.signals]
        right = self._current_width(trace, names)
        scale = (f'{self.columns_per_tick} columns/tick' if self.columns_per_tick > 1
                 else f'{self.ticks_per_column} ticks/column')
        out = [[('', f'ticks {self.start}..{min(trace.end,self.start+self.span-1)} / {trace.end} | {tick_ps} ps/tick | {scale} | scroll {self.speed}x | height {self.row_height} | {self.bus_format} | colors {"on" if self.colors else "off"}')],
               [('', 'Legend: '),(LOW,'_ low'),('', '  '),(HIGH,'‾ high'),('', '  '),
                (UNKNOWN,'x unknown'),('', '  '),(HIGH_Z,'z high-Z'),('', '  │ edge  '),
                (BUS,'= bus/value'),('', '  · no sample')],
               [('', f'{"SIGNAL":24} {"WAVEFORM"[:self.columns]:{self.columns}}  {"CURRENT":>{right}}')]]
        if trace.trigger_names:
            out[1].extend([('', '  '), (UNKNOWN, '^ trigger')])
        backgrounds = [''] * self.columns
        if self.ruler:
            ruler, backgrounds = self._ruler_lines(trace.end)
            out.extend(ruler)
        out.append([('', '─'*(24+1+self.columns+2+right))])
        if row_signals is not None:
            row_signals[:] = [None] * len(out)
        bus_labels = {}
        for n in names:
            m=trace.signals[n]; height=self.heights.get(n,self.row_height); middle=height//2
            cells=list(self._cells(trace,n)); is_scalar=scalar(m)
            # Each grid cell has exactly one terminal-width character.
            grid=[[('', ' ') for _ in cells] for _ in range(height)]
            for c,(v,edge,mixed,present) in enumerate(cells):
                if not present: continue
                style = logic_style(v) if is_scalar else BUS
                if mixed: style = '' if is_scalar else BUS
                if edge:
                    for r in range(height): grid[r][c]=(style,'│')
                elif v is None: grid[middle][c]=('','·')
                elif is_scalar:
                    state=str(v).upper()
                    if state in ('0','L'): r,ch=height-1,('_' if height==1 else '─')
                    elif state in ('1','H'): r,ch=0,('‾' if height==1 else '─')
                    elif state=='Z': r,ch=middle,'z'
                    else: r,ch=middle,'x'
                    grid[r][c]=(style,ch)
                else:
                    if height==1: grid[0][c]=(BUS,'=')
                    else:
                        grid[0][c]=(BUS,'─')
                        if height>2: grid[-1][c]=(BUS,'─')
            if not is_scalar:
                # Label each contiguous, unambiguous stable segment. Never put a
                # value across a transition or print a misleading truncated number.
                changes = trace.changes.get(n, [])
                c=0
                while c<len(cells):
                    v,edge,mixed,present=cells[c]
                    if not present or v is None or edge:
                        c+=1; continue
                    j=c+1
                    while j<len(cells) and cells[j]==(v,False,False,True): j+=1
                    label=format_value(v,m,self.formats.get(n,self.bus_format))
                    if len(label)<=j-c:
                        # Use the actual transition tick even when panning clips
                        # the left side or zoom combines several ticks in a column.
                        change = bisect_right(changes, self._column_tick(c), key=lambda item: item[0]) - 1
                        boundary = changes[change][0]
                        bus_labels.setdefault(boundary, []).append((len(out) + middle, c, j, label))
                    elif height>1:
                        grid[middle][c]=(BUS,'…')
                    c=j
            current=trace.value(n,trace.end)
            value=self.display_value(trace,n,trace.end)
            style=logic_style(current) if is_scalar else (BUS if current is not None else '')
            label=n if len(n)<=24 else n[:23]+'…'
            for r,row in enumerate(grid):
                if row_signals is not None:
                    row_signals.append(n)
                if self.ruler:
                    row = [(' '.join(filter(None, (style, bg))), char)
                           for (style, char), bg in zip(row, backgrounds)]
                padding = right - len(value) if r == middle else 0
                out.append([('',f'{label if r==middle else "":24} '),*row,
                            ('',' ' * (2 + padding)),(style,value if r==middle else '')])
        for labels in bus_labels.values():
            # Keep the widest label centered and align the others to its last
            # character when that placement fits their own stable intervals.
            _, start, stop, widest = max(labels, key=lambda item: (len(item[3]), -item[2]))
            edge = start + (stop - start + len(widest)) // 2
            for row, start, stop, label in labels:
                at = edge - len(label)
                if at < start or edge > stop:
                    at = start + (stop - start - len(label)) // 2
                for column, char in enumerate(label, at):
                    style = f'{BUS} {backgrounds[column]}'.rstrip()
                    out[row][1 + column] = (style, char)
        event_ticks = {name: [] for name in trace.trigger_names}
        for event in trace.events:
            event_ticks[event['name']].append(event['tick'])
        for name, ticks in event_ticks.items():
            label = f'^ {name}'
            if len(label) > 24:
                label = label[:23] + '…'
            row = [('', f'{label:24} ')]
            for column, bg in enumerate(backgrounds):
                start = self._column_tick(column)
                i = bisect_right(ticks, start - 1)
                hit = (column % self.columns_per_tick == 0 and i < len(ticks)
                       and ticks[i] < start + self.ticks_per_column)
                style = f'{UNKNOWN} {bg}'.strip() if hit else bg
                row.append((style, '^' if hit else ' '))
            out.append(row)
            if row_signals is not None:
                row_signals.append(('trigger', name))
        if not self.colors:
            out=[[('',text) for _,text in line] for line in out]
        return out

    def render(self, trace, names=None, tick_ps=1000):
        """Backwards-compatible plain text API; use render_lines for colors."""
        return plain_text(self.render_lines(trace,names,tick_ps))

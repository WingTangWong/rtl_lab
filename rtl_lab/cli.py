"""A shell-like terminal workbench with standard line editing and bracketed paste."""
import argparse
import json
import shlex
import shutil
import sys
from pathlib import Path
from dataclasses import asdict
from .session import Session
from .wave import Viewport, plain_text, formatted_text
from prompt_toolkit.lexers import Lexer

HELP='''Simulation (time is in ticks; set stages a write until the next tick):
  signals                         list ports, internals and unavailable declarations
  set NAME VALUE                  decimal, 0b binary, 0x hexadecimal, or X/Z logic
  bits NAME BITSTRING              explicit raw bit string
  get NAME                        current settled value
  run TICKS | step [TICKS]         advance simulation
  periodic NAME HALF [LOW HIGH]   drive low on next tick; toggle every HALF ticks
  stop NAME                       cancel periodic driver and pending write
  history                         recorded state-changing commands and cursor
  undo [N] | redo [N]              move by whole commands (restart + replay)
  seek INDEX [OFFSET]              move to command boundary or inside a run
  goto TICK | back [TICKS]         move by simulation time
  replay                          replay current prefix and compare trace
  rebuild [ROOT]                  reread source files and replay; report match
  save FILE.rtlrun                 portable run archive (sources + journal + trace)
  logs                            complete simulator/build logs
  native FILE.fst|vcd|ghw         replay and export raw simulator waveform
Waveform view (no impact on simulated state):
  view                            show selected waveforms
  watch NAME [NAME ...] | watch all | watch ports
  speed 1|2|4|8                   horizontal scroll multiplier
  scroll left|right [N]           move N scroll increments
  zoom in|out                      zoom time; magnify individual ticks as needed
  height N                         default waveform row height (1..8)
  height NAME N|default            override/reset a single signal row height
  format bin|hex|dec|signed|oct     default multi-bit value display format
  format NAME FORMAT|default      override/reset format for a single signal
  colors on|off|toggle             toggle waveform colors
  tail                             follow latest time
  select START END                mark inclusive time slice (ticks)
  export FILE.csv|json|vcd [START END [NAME ...]]
                                  default: selected interval and watched signals
  help | quit
TUI keys: F2/F3 scroll, F4/F5 zoom, F6 cycle speed, F7 follow, F8 help, F9 colors.
'''

COMMANDS = 'signals set bits get run step periodic stop history undo redo seek goto back replay rebuild save logs native view watch speed scroll zoom height format colors tail select export help quit'.split()

class WaveLexer(Lexer):
    """Decorate a normal read-only prompt_toolkit buffer without inserting ANSI codes."""
    def __init__(self):
        self.lines=[]; self.text=''; self.revision=0
    def update(self, lines):
        self.lines=lines; self.text=plain_text(lines); self.revision+=1
        return self.text
    def invalidation_hash(self): return self.revision
    def lex_document(self, document):
        if document.text != self.text:
            return lambda i: [('',document.lines[i])]
        rows=self.lines
        return lambda i: rows[i] if 0<=i<len(rows) else []


def print_wave(lines):
    if sys.stdout.isatty():
        from prompt_toolkit import print_formatted_text
        from prompt_toolkit.formatted_text import FormattedText
        print_formatted_text(FormattedText(formatted_text(lines)))
    else:
        print(plain_text(lines))

class Console:
    def __init__(self, session):
        self.s=session
        self.v=Viewport(**{k:v for k,v in session.view.get('viewport',{}).items() if k in Viewport.__dataclass_fields__})
        self.watched=session.view.get('watched')
        self.selection=session.view.get('selection')
    def persist_view(self):
        self.s.view={'viewport':asdict(self.v),'watched':self.watched,'selection':self.selection}
    def names(self):
        if self.watched is not None: return [n for n in self.watched if n in self.s.signals]
        return [n for n,m in self.s.signals.items() if m.get('visible')]
    def render_lines(self,width=None):
        width=width or shutil.get_terminal_size((100,30)).columns
        names=self.names()
        self.v.fit_width(self.s.trace,names,width)
        return self.v.render_lines(self.s.trace,names,self.s.project.tick_ps)
    def render(self,width=None):
        return plain_text(self.render_lines(width))
    def _n(self,args,i,default=None): return int(args[i]) if len(args)>i else default
    def execute_many(self,text):
        results=[]
        for line in text.splitlines():
            if not line.strip() or line.lstrip().startswith('#'): continue
            result=self.execute(line)
            if result: results.append(result)
        return '\n'.join(results)
    def execute(self,line):
        a=shlex.split(line)
        if not a: return ''
        cmd=a.pop(0).lower(); s=self.s
        s.audit.append({'op':'user_command','text':line})
        counts={k:(0,0) for k in ('signals','history','replay','logs','view','tail','help','quit','exit')}
        counts.update({k:(1,1) for k in ('get','stop','goto','save','native','speed','zoom','colors','color')})
        counts.update({k:(0,1) for k in ('run','step','undo','redo','back','rebuild')})
        counts.update({k:(2,2) for k in ('set','bits','select')})
        counts.update({'height':(1,2),'format':(1,2),'seek':(1,2),'scroll':(1,2),'watch':(1,10**9),'export':(1,10**9),'periodic':(2,4),'set-periodic':(2,4)})
        if cmd in counts and not counts[cmd][0]<=len(a)<=counts[cmd][1]: raise ValueError(f'Wrong number of arguments for {cmd}; enter help')
        if cmd in ('periodic','set-periodic') and len(a)==3: raise ValueError('Specify both low and high values, or neither')
        if cmd=='export' and len(a)==2: raise ValueError('Specify both start and end, or neither')
        if cmd in ('quit','exit'): raise EOFError
        if cmd=='help': return HELP
        if cmd=='signals':
            return '\n'.join(f'{n:32} {str(m.get("width") or "?"):>4} {m.get("direction","unknown"):8} {"visible" if m.get("visible") else "hidden":8} {"drive" if m.get("writable") else "read":5} {s.get(n)}' for n,m in s.signals.items())+'\n'+'\n'.join(s.warnings)
        if cmd=='get': return f'{a[0]} = {s.get(a[0])}'
        if cmd=='set': s.set(a[0],a[1]); return f'{a[0]} staged for tick {s.time+1}'
        if cmd=='bits': s.set_bits(a[0],a[1]); return f'{a[0]} staged for tick {s.time+1}'
        if cmd in ('run','step'): s.run(self._n(a,0,1)); return self.render()
        if cmd in ('periodic','set-periodic'): s.periodic(a[0],int(a[1]),*(a[2:] or [0,1])); return f'{a[0]} periodic driver scheduled'
        if cmd=='stop': s.stop(a[0]); return 'Stopped'
        if cmd=='history': return '\n'.join([f'Cursor: {s.cursor} at tick {s.time}',*[f'{i:4} {json.dumps(c)}' for i,c in enumerate(s.journal)]])
        if cmd in ('undo','redo','back','goto','seek'):
            if cmd=='undo': s.undo(self._n(a,0,1))
            elif cmd=='redo': s.redo(self._n(a,0,1))
            elif cmd=='back': s.rewind(self._n(a,0,1))
            elif cmd=='goto': s.seek_time(int(a[0]))
            else: s.seek(int(a[0]),self._n(a,1,0))
            self.v.tail(s.time); return self.render()
        if cmd=='replay': return 'Replay matched' if s.replay() else 'Replay differed'
        if cmd=='rebuild': return 'Rebuilt: trace matched' if s.rebuild(a[0] if a else None) else 'Rebuilt: trace changed'
        if cmd=='logs': return s.backend.logs() if s.backend else s.last_error
        if cmd=='native': return f'Exported {s.export_native(a[0])}'
        if cmd=='save': self.persist_view(); return f'Saved {s.save(a[0])}'
        if cmd=='watch':
            if a==['all']: self.watched=None
            elif a==['ports']: self.watched=[n for n,m in s.signals.items() if m.get('direction') in ('input','output','inout')]
            else:
                for n in a:
                    if n not in s.signals: raise KeyError(n)
                self.watched=a
            return self.render()
        if cmd=='view': return self.render()
        if cmd=='speed':
            n=int(a[0]);
            if n not in (1,2,4,8): raise ValueError('Speed must be 1, 2, 4 or 8')
            self.v.speed=n; return self.render()
        if cmd=='scroll':
            if a[0] not in ('left','right'): raise ValueError('scroll left or right')
            self.v.scroll((-1 if a[0]=='left' else 1)*self._n(a,1,1),s.time); return self.render()
        if cmd=='zoom':
            if a[0] not in ('in','out'): raise ValueError('zoom in or out')
            self.v.zoom(1 if a[0]=='out' else -1,s.time); return self.render()
        if cmd in ('height','format'):
            name=a[0] if len(a)==2 else None
            if name is not None and name not in s.signals: raise KeyError(name)
            if cmd=='height': self.v.set_height(a[-1].lower(),name)
            else: self.v.set_format(a[-1].lower(),name)
            return self.render()
        if cmd in ('colors','color'):
            mode=a[0].lower()
            if mode not in ('on','off','toggle'): raise ValueError('colors on, off or toggle')
            self.v.colors=not self.v.colors if mode=='toggle' else mode=='on'
            return self.render()
        if cmd=='tail': self.v.tail(s.time); return self.render()
        if cmd=='select':
            start,end=map(int,a)
            if not 0<=start<=end<=s.time: raise ValueError('Selection outside recorded time')
            self.selection=[start,end]; return f'Selected {start}..{end}'
        if cmd=='export':
            start,end=(map(int,a[1:3]) if len(a)>=3 else (self.selection or [0,s.time]))
            return f'Exported {s.export(a[0],start=start,end=end,names=a[3:] or self.names())}'
        raise ValueError(f'Unknown command: {cmd}; enter help')

def repl(console):
    from prompt_toolkit import PromptSession
    from prompt_toolkit.completion import WordCompleter
    from prompt_toolkit.history import InMemoryHistory
    p=PromptSession(history=InMemoryHistory(),completer=WordCompleter(COMMANDS+list(console.s.signals),ignore_case=True))
    print_wave(console.render_lines()); print('Type help for commands.')
    while True:
        try:
            line=p.prompt(f'rtl[{console.s.time}]> '); out=console.execute_many(line)
            if out:
                if out.startswith('ticks ') and out==console.render(): print_wave(console.render_lines())
                else: print(out)
        except EOFError: return
        except KeyboardInterrupt: print('\nInterrupted (use replay if simulator was stopped)')
        except Exception as e: print(f'Error: {e}',file=sys.stderr)

def tui(console):
    """Use prompt_toolkit's real editable buffer, history, paste and scrolling."""
    from prompt_toolkit.application import Application
    from prompt_toolkit.layout import Layout, HSplit, Window
    from prompt_toolkit.layout.controls import FormattedTextControl
    from prompt_toolkit.widgets import TextArea
    from prompt_toolkit.key_binding import KeyBindings
    from prompt_toolkit.history import InMemoryHistory
    from prompt_toolkit.completion import WordCompleter
    from prompt_toolkit.document import Document
    from prompt_toolkit.lexers import DynamicLexer
    import threading
    wave_lexer=WaveLexer()
    wave=TextArea(text='',read_only=True,scrollbar=True,wrap_lines=False,lexer=DynamicLexer(lambda: wave_lexer))
    log=TextArea(text='Type help for commands.\n',height=10,read_only=True,scrollbar=True,wrap_lines=True)
    entry=TextArea(height=1,prompt='rtl> ',multiline=False,history=InMemoryHistory(),completer=WordCompleter(COMMANDS+list(console.s.signals)))
    status={'busy':False,'last_width':0}
    bindings=KeyBindings()
    def put(area,text,append=False):
        full=area.text+'\n'+text if append else text
        # No custom text input implementation; prompt_toolkit owns cursor and buffer.
        area.buffer.set_document(Document(full,len(full) if append else 0),bypass_readonly=True)
    def header():
        return f' RTL LAB | {console.s.project.top} | {"working..." if status["busy"] else "ready"} | F2/F3 pan F4/F5 zoom F6 speed F7 tail F8 help F9 colors Ctrl-W focus Ctrl-Q quit '
    def refresh():
        width=app.output.get_size().columns
        status['last_width']=width
        old=wave.buffer.document
        text=wave_lexer.update(console.render_lines(max(1,width-1)))  # scrollbar uses one column
        doc=Document(text)
        cursor=doc.translate_row_col_to_index(min(old.cursor_position_row,doc.line_count-1),old.cursor_position_col)
        wave.buffer.set_document(Document(text,cursor),bypass_readonly=True)
        app.invalidate()
    def resize(app):
        if not status['busy'] and app.output.get_size().columns!=status['last_width']: refresh()
    def dispatch(line):
        if status['busy']: return
        status['busy']=True; put(log,'> '+line,True); app.invalidate()
        def work():
            try: out=console.execute_many(line)
            except EOFError:
                app.loop.call_soon_threadsafe(app.exit); return
            except BaseException as e: out='Error: '+str(e)
            def done():
                status['busy']=False
                if out and not out.startswith('ticks '): put(log,out,True)
                refresh()
            app.loop.call_soon_threadsafe(done)
        threading.Thread(target=work,daemon=True).start()
    def accept(buf):
        if status['busy']: return True
        dispatch(buf.text); return False
    entry.buffer.accept_handler=accept
    for key,line in [('f2','scroll left'),('f3','scroll right'),('f4','zoom in'),('f5','zoom out'),('f7','tail'),('f8','help'),('f9','colors toggle')]:
        def bind(key,line):
            @bindings.add(key)
            def handler(event): dispatch(line)
        bind(key,line)
    @bindings.add('f6')
    def cycle(event): dispatch('speed '+str(1 if console.v.speed==8 else console.v.speed*2))
    @bindings.add('c-w')
    def focus(event): event.app.layout.focus_next()
    @bindings.add('s-tab')
    def previous(event): event.app.layout.focus_previous()
    @bindings.add('c-q')
    def quit_app(event):
        if not status['busy']: event.app.exit()
    layout=Layout(HSplit([Window(FormattedTextControl(header),height=1),wave,Window(height=1,char='─'),log,entry]),focused_element=entry)
    app=Application(layout=layout,key_bindings=bindings,full_screen=True,mouse_support=True,before_render=resize)
    app.run(pre_run=refresh)

def _pairs(items):
    out={}
    for item in items:
        k,sep,v=item.partition('=')
        if not sep or not k: raise ValueError(f'Expected NAME=VALUE: {item}')
        out[k]=v
    return out

def main(argv=None):
    p=argparse.ArgumentParser(description='Interactive replayable RTL simulation')
    sub=p.add_subparsers(dest='action',required=True)
    load=sub.add_parser('load'); load.add_argument('sources',nargs='+'); load.add_argument('--top'); load.add_argument('--backend',choices=['icarus','verilator','ghdl']); load.add_argument('--root'); load.add_argument('--tick-ps',type=int,default=1000); load.add_argument('--seed',type=int,default=1)
    load.add_argument('-I','--include',action='append',default=[]); load.add_argument('--asset',action='append',default=[]); load.add_argument('-D','--define',action='append',default=[]); load.add_argument('--parameter',action='append',default=[]); load.add_argument('--direction',action='append',default=[]); load.add_argument('--env',action='append',default=[]); load.add_argument('--build-arg',action='append',default=[]); load.add_argument('--test-arg',action='append',default=[]); load.add_argument('--plusarg',action='append',default=[])
    for q in [load,sub.add_parser('restore')]:
        if q is not load: q.add_argument('file'); q.add_argument('--allow-divergence',action='store_true')
        q.add_argument('--tui',action='store_true'); q.add_argument('--script',type=Path); q.add_argument('--timeout',type=float,default=120)
    view=sub.add_parser('view'); view.add_argument('file'); view.add_argument('--start',type=int); view.add_argument('--zoom',type=int); view.add_argument('--magnify',type=int); view.add_argument('--signals',nargs='+'); view.add_argument('--columns',type=int); view.add_argument('--height',type=int); view.add_argument('--format'); view.add_argument('--colors',choices=['on','off'])
    export=sub.add_parser('export'); export.add_argument('file'); export.add_argument('output'); export.add_argument('--start',type=int,default=0); export.add_argument('--end',type=int); export.add_argument('--signals',nargs='+')
    a=p.parse_args(argv)
    try:
        if a.action in ('view','export'):
            trace,tick_ps,view_state=Session.read_trace(a.file)
            if a.action=='view':
                options={k:v for k,v in view_state.get('viewport',{}).items() if k in Viewport.__dataclass_fields__}
                options.update({k:v for k,v in {'start':a.start,'ticks_per_column':a.zoom,'columns_per_tick':a.magnify,'columns':a.columns,'row_height':a.height,'bus_format':a.format}.items() if v is not None})
                if a.start is not None: options['follow']=False
                if a.zoom is not None and a.magnify is None: options['columns_per_tick']=1
                if a.magnify is not None and a.zoom is None: options['ticks_per_column']=1
                if a.colors is not None: options['colors']=a.colors=='on'
                v=Viewport(**options)
                names=a.signals if a.signals is not None else view_state.get('watched')
                names=list(trace.signals) if names is None else names
                if a.columns is None: v.fit_width(trace,names,shutil.get_terminal_size((100,30)).columns)
                print_wave(v.render_lines(trace,names,tick_ps))
            else: trace.export(a.output,tick_ps=tick_ps,start=a.start,end=a.end,names=a.signals)
            return 0
        if a.action=='load':
            from .session import ENV_KEYS
            import os
            env={k:os.environ[k] for k in ENV_KEYS if k in os.environ}; env.update(_pairs(a.env))
            s=Session.load(a.sources,root=a.root,top=a.top,backend=a.backend,tick_ps=a.tick_ps,seed=a.seed,includes=a.include,assets=a.asset,defines=_pairs(a.define),parameters=_pairs(a.parameter),directions=_pairs(a.direction),environment=env,build_args=a.build_arg,test_args=a.test_arg,plusargs=a.plusarg,timeout=a.timeout)
        else: s=Session.restore(a.file,verify=not a.allow_divergence,timeout=a.timeout)
        with s:
            console=Console(s)
            for w in s.warnings: print('Warning: '+w,file=sys.stderr)
            if a.script:
                for line in a.script.read_text().splitlines():
                    if not line.strip() or line.lstrip().startswith('#'): continue
                    try:
                        out=console.execute_many(line)
                        if out: print(out)
                    except EOFError: break
            elif a.tui: tui(console)
            else: repl(console)
        return 0
    except Exception as e: print(str(e),file=sys.stderr); return 1

if __name__=='__main__': sys.exit(main())

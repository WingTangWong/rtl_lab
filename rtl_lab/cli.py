"""A shell-like terminal workbench with standard line editing and bracketed paste."""
import argparse
import json
import shlex
import shutil
import sys
from pathlib import Path
from dataclasses import asdict
from .backend import SIMULATOR_EXECUTABLES, VHDL_BACKENDS
from .hierarchy import modules, render_hierarchy
from .cli_help import COMMANDS, STARTUP_HELP, command_help
from .session import DEFAULT_RUNOUT, Session
from .triggers import is_trigger_signal
from .wave import Viewport, plain_text, formatted_text
from prompt_toolkit.lexers import Lexer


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

def visible_ports(signals):
    return [name for name, meta in signals.items() if '.' not in name and meta.get('visible')
            and meta.get('direction') in ('input', 'output', 'inout')]


class Console:
    def __init__(self, session):
        self.s=session
        self.v=Viewport(**{k:v for k,v in session.view.get('viewport',{}).items() if k in Viewport.__dataclass_fields__})
        self.watched=session.view.get('watched')
        self.visible_only = session.view.get('visible_only', False)
        self.selection=session.view.get('selection')
        self.hierarchy_open = False
        self.log_maximized = False
        self.show_internals = session.view.get('hierarchy_internals', False)
        self.collapsed_modules = set(session.view.get('collapsed_modules', []))
        self.last_pause = ''
        self.runout = session.view.get('runout', DEFAULT_RUNOUT)

    def persist_view(self):
        self.s.view={'viewport':asdict(self.v),'watched':self.watched,'selection':self.selection,
                     'hierarchy_internals':self.show_internals,'collapsed_modules':sorted(self.collapsed_modules),
                     'runout':self.runout,'visible_only':self.visible_only}
    def names(self):
        signals = self.s.signals
        if self.visible_only:
            return visible_ports(signals)
        if self.watched is not None:
            return [name for name in self.watched if name in signals]
        return [name for name, meta in signals.items() if meta.get('visible')]
    def render_lines(self,width=None,*,row_signals=None):
        width=width or shutil.get_terminal_size((100,30)).columns
        names=self.names()
        self.v.fit_width(self.s.trace,names,width)
        return self.v.render_lines(self.s.trace,names,self.s.project.tick_ps,row_signals=row_signals)
    def render(self,width=None):
        return plain_text(self.render_lines(width))
    def hierarchy_modules(self):
        return modules(self.s.project.top, self.s.hierarchy, self.s.signals,
                       case_insensitive=self.s.project.backend in VHDL_BACKENDS)

    def hierarchy_lines(self, row_modules=None):
        def pin_value(name):
            if self.s.signals[name].get('visible'):
                return self.v.display_value(self.s.trace, name, self.s.time)
            return None

        return render_hierarchy(self.s.project.top, self.s.project.sources, self.hierarchy_modules(),
                                self.collapsed_modules, self.show_internals, pin_value=pin_value,
                                row_modules=row_modules)

    def hierarchy_command(self, args):
        if len(args) == 2 and args[0] == 'fold':
            path = '' if args[1] == '.' else args[1]
            if path not in self.hierarchy_modules():
                raise KeyError(args[1])
            self.collapsed_modules.symmetric_difference_update({path})
            self.hierarchy_open = True
        elif args in ([], ['on'], ['off'], ['toggle'], ['internals']):
            if args == ['internals']:
                self.show_internals = not self.show_internals
            self.hierarchy_open = not self.hierarchy_open if args == ['toggle'] else args != ['off']
        else:
            raise ValueError('Use hierarchy [on|off|toggle|internals|fold INSTANCE]')
        return plain_text(self.hierarchy_lines()) if self.hierarchy_open else self.render()

    def _n(self,args,i,default=None): return int(args[i]) if len(args)>i else default
    def execute_many(self,text):
        self.last_pause = ''
        results=[]
        for line in text.splitlines():
            if not line.strip(): continue
            result=self.execute(line)
            if result: results.append(result)
            if self.last_pause: break
        return '\n'.join(results)
    def execute(self, line):
        self.last_pause = ''
        if line.lstrip().startswith('#'):
            comment = line.lstrip()[1:].strip()
            self.s.record_audit('comment', comment=comment)
            return '# ' + comment
        first = len(self.s.audit)
        self.persist_view()
        result = self._execute_command(line)
        notes = ['# ' + item['comment'] for item in self.s.audit[first:] if item['op'] == 'branch']
        if notes:
            return '\n'.join([*notes, *([result] if result and not result.startswith('ticks ') else [])])
        return result

    def _execute_command(self,line):
        a=shlex.split(line)
        if not a: return ''
        cmd=a.pop(0).lower(); s=self.s
        s.record_audit('user_command', text=line, cursor=asdict(s.cursor))
        counts={k:(0,0) for k in ('signals','history','replay','logs','view','tail','quit','exit','continue')}
        counts.update({k:(1,1) for k in ('get','stop','goto','save','native','speed','zoom','colors','color','ruler')})
        counts.update({k:(0,1) for k in ('step','undo','redo','back','rebuild','runout','maximize')})
        counts.update({k:(2,2) for k in ('bits','select','grid')})
        counts.update({'height':(1,2),'format':(1,2),'seek':(1,2),'scroll':(1,2),'watch':(1,10**9),'export':(1,10**9),'periodic':(2,4),'set-periodic':(2,4)})
        if cmd in counts and not counts[cmd][0]<=len(a)<=counts[cmd][1]: raise ValueError(f'Wrong number of arguments for {cmd}; enter help')
        if cmd in ('periodic','set-periodic') and len(a)==3: raise ValueError('Specify both low and high values, or neither')
        if cmd=='export' and len(a)==2: raise ValueError('Specify both start and end, or neither')
        if cmd in ('quit','exit'): raise EOFError
        if cmd == 'help':
            return command_help(a)
        if cmd == 'maximize':
            mode = a[0].lower() if a else 'toggle'
            if mode not in ('on', 'off', 'toggle'):
                raise ValueError('Use maximize [on|off|toggle]')
            self.log_maximized = not self.log_maximized if mode == 'toggle' else mode == 'on'
            return ''
        if cmd=='signals':
            return '\n'.join(f'{n:32} {str(m.get("width") or "?"):>4} {m.get("direction","unknown"):8} {"visible" if m.get("visible") else "hidden":8} {"drive" if m.get("writable") else "read":5} {s.get(n)}' for n,m in s.signals.items())+'\n'+'\n'.join(s.warnings)
        if cmd=='get': return f'{a[0]} = {s.get(a[0])}'
        if cmd == 'set':
            if a and a[0].lower() == 'event' and len(a) != 2:
                return self.schedule_event(a[1:])
            if len(a) != 2:
                raise ValueError('Use set NAME VALUE or set event; enter help')
            s.set(a[0], a[1])
            return f'{a[0]} staged for tick {s.time + 1}'
        if cmd=='bits': s.set_bits(a[0],a[1]); return f'{a[0]} staged for tick {s.time+1}'
        if cmd == 'runout':
            if a:
                limit = int(a[0])
                if limit < 1:
                    raise ValueError('Runout must be at least one tick')
                self.runout = limit
            return f'Runout: {self.runout} ticks'
        if cmd in ('run', 'step', 'continue'):
            if cmd == 'continue':
                result = s.continue_run()
            elif cmd == 'run' and a and a[0].lower() == 'until':
                result = self.run_until(a[1:])
            else:
                if len(a) > 1:
                    raise ValueError('Use run TICKS or run until TARGET [runout TICKS]')
                result = s.run(self._n(a, 0, 1))
            reason = result.get('reason')
            paused = result.get('paused', [])
            if reason == 'watch':
                hits = ', '.join(f"{event['name']} ({event['edge']})" for event in result['watch_hits'])
                message = f'Watch hit at tick {s.time}: {hits}.'
                if paused:
                    self.last_pause = message
                return message
            if paused:
                names = ', '.join(f"{event['name']} ({event['edge']})" for event in paused)
                self.last_pause = f"Paused at tick {s.time}: {names}. {result['remaining']} ticks remaining."
                return self.last_pause
            if reason == 'checkpoint':
                return f'Reached checkpoint at tick {s.time}.'
            if reason == 'runout':
                return f'Runout reached at tick {s.time}.'
            if result.get('events'):
                return f"Reached tick {s.time}. Recorded {len(result['events'])} trigger events."
            return self.render()
        if cmd == 'trigger':
            return self.trigger_command(a)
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
        if cmd=='logs':
            notes = [f"# {entry['comment']}" for entry in s.audit if 'comment' in entry]
            output = s.backend.logs() if s.backend else s.last_error
            return '\n'.join([*notes, output])
        if cmd=='native': return f'Exported {s.export_native(a[0])}'
        if cmd=='save': self.persist_view(); return f'Saved {s.save(a[0])}'
        if cmd == 'hierarchy':
            return self.hierarchy_command(a)
        if cmd=='watch':
            if a == ['all']:
                self.watched = None
                self.visible_only = False
            elif a in (['visible'], ['visible', 'toggle'], ['visible', 'on'], ['visible', 'off']):
                self.visible_only = not self.visible_only if a[-1] in ('visible', 'toggle') else a[-1] == 'on'
            elif a==['ports']:
                self.watched=[n for n,m in s.signals.items() if m.get('direction') in ('input','output','inout')]
                self.visible_only = False
            else:
                for n in a:
                    if n not in s.signals: raise KeyError(n)
                self.watched=a
                self.visible_only = False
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
        if cmd in ('colors','color','ruler'):
            mode=a[0].lower()
            option = 'ruler' if cmd == 'ruler' else 'colors'
            if mode not in ('on','off','toggle'): raise ValueError(f'{option} on, off or toggle')
            setattr(self.v, option, not getattr(self.v, option) if mode == 'toggle' else mode == 'on')
            return self.render()
        if cmd == 'grid':
            kind, interval = (arg.lower() for arg in a)
            if kind not in ('major', 'minor'):
                raise ValueError('Use grid major|minor auto|off|TICKS')
            setattr(self.v, f'{kind}_grid', self.v.grid_interval(interval))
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

    def run_until(self, args):
        limit = self.runout
        if len(args) >= 2 and args[-2].lower() == 'runout':
            limit = int(args[-1])
            args = args[:-2]
        if args and args[0].lower() == 'watch' and len(args) <= 2:
            return self.s.run_until(watch=args[1] if len(args) == 2 else None, runout=limit)
        if len(args) == 1:
            try:
                tick = int(args[0])
            except ValueError:
                return self.s.run_until(watch=args[0], runout=limit)
            return self.s.run_until(checkpoint=tick, runout=limit)
        raise ValueError('Use run until TICK or run until watch [NAME], optionally followed by runout TICKS')

    def schedule_event(self, args):
        window = {}
        if len(args) >= 3 and args[0].lower() == 'at':
            start = int(args[1])
            action = args[2:]
            if len(action) >= 2 and action[-2].lower() == 'for':
                window['duration'] = int(action[-1])
                action = action[:-2]
        elif len(args) >= 5 and args[0].lower() == 'from' and args[2].lower() == 'to':
            start = int(args[1])
            window['end'] = int(args[3])
            action = args[4:]
        else:
            raise ValueError('Use set event at TICK ACTION [for DURATION] or set event from START to END ACTION')

        if action and action[0].startswith('[') and action[-1].endswith(']'):
            action = [*action]
            action[0] = action[0][1:]
            action[-1] = action[-1][:-1]
            action = [arg for arg in action if arg]
        if len(action) >= 3 and action[0].lower() == 'set':
            _, name, value, *choices = action
            if value.lower() in ('random', 'random_values', 'random_ranges'):
                first, last = self.s.schedule_random(name, value, choices, start=start, **window)
            elif not choices:
                first, last = self.s.schedule_set(name, value, start=start, **window)
            else:
                raise ValueError('Use a single VALUE or a RANDOM, RANDOM_VALUES, or RANDOM_RANGES source')
        elif len(action) == 5 and action[0].lower() == 'periodic':
            _, name, half, high, low = action
            first, last = self.s.schedule_periodic(name, int(half), high, low, start=start, **window)
        else:
            raise ValueError('Event action must be set SIGNAL VALUE or periodic SIGNAL HALF HIGH LOW')
        return (f'Scheduled {name} from tick {first} through {last}' if last is not None
                else f'Scheduled periodic drive on {name} starting at tick {first}')

    def trigger_status(self, name):
        state = self.s.triggers
        event = state.active.get(name)
        if event:
            return f"Triggered at tick {event['tick']}"
        return 'Armed' if name in state.rules else 'Removed'

    def trigger_command(self, args):
        s = self.s
        action = args[0] if args else 'status'
        values = args[1:]
        if action == 'add' and len(values) in (3, 4):
            s.add_trigger(*values)
            return f"Armed trigger {values[-1] if len(values) == 4 else values[0]}"
        if action == 'clear' and len(values) == 1:
            s.clear_trigger(values[0])
            return f'Cleared trigger {values[0]}'
        if action == 'remove' and len(values) == 1:
            s.remove_trigger(values[0])
            return f'Removed trigger {values[0]}'
        if action in ('status', 'history') and len(values) <= 1:
            names = values or s.trace.trigger_names
            if values and values[0] not in s.trace.trigger_names:
                raise KeyError(values[0])
            if action == 'history':
                return '\n'.join(f"Tick {e['tick']}: {e['name']} ({e['signal']} {e['edge']}, {e['action']})"
                                 for e in s.trace.events if e['name'] in names) or 'No trigger events'
            lines = []
            for name in names:
                rule = s.triggers.rules.get(name)
                config = f" ({rule['signal']} {rule['edge']}, {rule['action']})" if rule else ''
                lines.append(f'{name}{config}: {self.trigger_status(name)}')
            if s.triggers.remaining:
                lines.append(f'{s.triggers.remaining} ticks remaining. Enter continue to resume.')
            return '\n'.join(lines) or 'No triggers configured'
        raise ValueError('Use trigger add SIGNAL rise|fall|both log|pause [NAME], '
                         'trigger status|history [NAME], or trigger clear|remove NAME')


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

def tui(console, *, startup_log=()):
    """Use prompt_toolkit's real editable buffer, history, paste and scrolling."""
    from prompt_toolkit.application import Application
    from prompt_toolkit.layout import ConditionalContainer, Float, FloatContainer, Layout, HSplit, VSplit, Window
    from prompt_toolkit.layout.controls import FormattedTextControl
    from prompt_toolkit.layout.dimension import Dimension
    from prompt_toolkit.widgets import Frame, TextArea
    from prompt_toolkit.key_binding import KeyBindings
    from prompt_toolkit.history import InMemoryHistory
    from prompt_toolkit.completion import WordCompleter
    from prompt_toolkit.document import Document
    from prompt_toolkit.lexers import DynamicLexer
    from prompt_toolkit.filters import Condition, has_focus
    import threading
    wave_lexer=WaveLexer()
    wave=TextArea(text='',read_only=True,scrollbar=True,wrap_lines=False,lexer=DynamicLexer(lambda: wave_lexer))
    log=TextArea(text='Type help for commands. F12 expands the log.\n',
                 height=lambda: None if console.log_maximized else 10,
                 read_only=True,scrollbar=True,wrap_lines=True)
    entry=TextArea(height=1,prompt='rtl> ',multiline=False,history=InMemoryHistory(),completer=WordCompleter(COMMANDS+list(console.s.signals)))
    status={'busy':False,'last_width':0}
    row_signals = []
    row_modules = []
    hierarchy_lexer = WaveLexer()
    maximized = Condition(lambda: console.log_maximized)
    showing_hierarchy = ~maximized & Condition(lambda: console.hierarchy_open)
    side_by_side = showing_hierarchy & Condition(lambda: status['last_width'] >= 120)
    showing_wave = ~maximized & (~showing_hierarchy | side_by_side)

    def hierarchy_width():
        width = status['last_width']
        return max(1, (width - 1) // 2 if side_by_side() else width)

    hierarchy = TextArea(text='', read_only=True, scrollbar=True, wrap_lines=False,
                         width=lambda: Dimension.exact(hierarchy_width()),
                         lexer=hierarchy_lexer)
    was_showing_hierarchy = False
    menu_name = None
    menu_index = 0
    menu_options = []
    action_command = None
    action_form = TextArea(height=1, multiline=False, dont_extend_height=True)
    bindings=KeyBindings()

    def menu_text():
        lines = []
        for i, (label, _, _) in enumerate(menu_options):
            if i:
                lines.append(('', '\n'))
            lines.append(('reverse' if i == menu_index else '', f' {label} '))
        return lines

    menu_control = FormattedTextControl(menu_text, focusable=True)
    menu_window = Window(menu_control, dont_extend_height=True)
    action_hint = Window(FormattedTextControl(lambda: action_command[2] if action_command else ''), height=1)
    choosing = Condition(lambda: menu_name is not None and action_command is None)
    editing = Condition(lambda: action_command is not None)
    popup = ConditionalContainer(
        Frame(HSplit([
            ConditionalContainer(menu_window, filter=choosing),
            ConditionalContainer(HSplit([action_hint, action_form]), filter=editing),
            Window(FormattedTextControl(' Enter confirm  Esc cancel '), height=1),
        ]), title=lambda: menu_name or '', style='bg:#303a49 fg:#f2f2f2'),
        filter=Condition(lambda: menu_name is not None),
    )

    def close_menu():
        nonlocal menu_name, action_command
        menu_name = action_command = None
        app.layout.focus(wave if showing_wave() else hierarchy)
        app.invalidate()

    @bindings.add('enter', filter=has_focus(hierarchy), eager=True)
    def fold_module(event):
        if not status['busy']:
            row = hierarchy.buffer.document.cursor_position_row
            if row < len(row_modules) and row_modules[row] is not None:
                dispatch(shlex.join(['hierarchy', 'fold', row_modules[row][1] or '.']))

    @bindings.add('enter', filter=has_focus(wave), eager=True)
    def open_menu(event):
        nonlocal menu_name, menu_index, menu_options
        if status['busy']:
            return
        row = wave.buffer.document.cursor_position_row
        name = row_signals[row]
        if name is None:
            return
        menu_index = 0
        if isinstance(name, tuple):
            menu_name = name[1]
            menu_options = [(console.trigger_status(menu_name), 'trigger status', None),
                            ('Show event history', 'trigger history', None)]
            if console.s.triggers.remaining:
                menu_options.append(('Continue paused run', 'continue', None))
            if menu_name in console.s.triggers.rules:
                if menu_name in console.s.triggers.active:
                    menu_options.append(('Clear triggered status', 'trigger clear', None))
                menu_options.append(('Remove trigger', 'trigger remove', None))
        else:
            menu_name = name
            menu_options = [('Read current value', 'get', None)]
            meta = console.s.signals[name]
            if meta.get('writable'):
                menu_options.append(('Set value at next tick', 'set', 'Value (decimal, 0b, 0x, or logic)'))
                if meta.get('kind') == 'logic':
                    menu_options.append(('Set raw bits at next tick', 'bits', 'Bit string (exact signal width)'))
                menu_options.extend([
                    ('Make periodic', 'periodic', 'Half-period in ticks [low high]'),
                    ('Stop periodic drive / pending write', 'stop', None),
                ])
            if is_trigger_signal(meta):
                menu_options.append(('Add or update edge trigger', 'trigger add',
                                     'rise|fall|both log|pause [name]'))
        # The waveform sits immediately below the one-line header. Retain
        # the popup anchor when focus moves from the waveform into the menu.
        info = wave.window.render_info
        below = 2 + info.cursor_position.y if info else 2
        height = len(menu_options) + 3
        terminal_height = event.app.output.get_size().rows
        menu_float.top = min(below, max(0, terminal_height - height))
        menu_float.left = hierarchy_width() + 1 if side_by_side() else 0
        event.app.layout.focus(menu_control)

    @bindings.add('up', filter=choosing)
    @bindings.add('down', filter=choosing)
    def move_menu(event):
        nonlocal menu_index
        step = -1 if event.key_sequence[-1].key == 'up' else 1
        menu_index = (menu_index + step) % len(menu_options)

    @bindings.add('enter', filter=choosing)
    def choose_action(event):
        nonlocal action_command
        option = menu_options[menu_index]
        _, command, hint = option
        if hint is not None:
            action_command = option
            action_form.buffer.reset()
            event.app.layout.focus(action_form)
        else:
            line = command if command == 'continue' else shlex.join([*command.split(), menu_name])
            close_menu()
            dispatch(line)

    def submit_action(buffer):
        if buffer.text.strip():
            line = shlex.join([*action_command[1].split(), menu_name]) + ' ' + ' '.join(buffer.text.splitlines())
            close_menu()
            dispatch(line)
        return True

    action_form.buffer.accept_handler = submit_action

    @bindings.add('escape', filter=choosing | editing, eager=True)
    def cancel_menu(event):
        close_menu()

    pause_message = ''
    previous_focus = None
    showing_pause = Condition(lambda: bool(pause_message))
    pause_control = FormattedTextControl(lambda: pause_message, focusable=True, show_cursor=False)
    pause_popup = ConditionalContainer(
        Frame(HSplit([
            Window(pause_control, wrap_lines=True, dont_extend_height=True),
            Window(FormattedTextControl(' Enter / Esc dismiss '), height=1),
        ]), title='Trigger hit', style='bg:#303a49 fg:#f2f2f2'),
        filter=showing_pause,
    )

    @bindings.add('enter', filter=showing_pause, eager=True)
    @bindings.add('escape', filter=showing_pause, eager=True)
    def dismiss_pause(event):
        nonlocal pause_message
        pause_message = ''
        focus = previous_focus
        if focus == wave.control and not showing_wave():
            focus = hierarchy.control if showing_hierarchy() else log.control
        elif focus == hierarchy.control and not showing_hierarchy():
            focus = wave.control if showing_wave() else log.control
        event.app.layout.focus(focus)

    def put(area, text, append=False, *, start_at_output=False):
        prefix = area.text + '\n' if append else ''
        full = prefix + text
        cursor = len(prefix) if start_at_output else len(full) if append else 0
        area.buffer.set_document(Document(full, cursor), bypass_readonly=True)
    def header():
        return f' RTL LAB | {console.s.project.top} | {"working..." if status["busy"] else "ready"} | F12 expand log F8 help Ctrl-W focus F11 hierarchy F2/F3 pan F4/F5 zoom F6 speed F7 tail F9 colors F10 ruler Ctrl-Q quit '
    def refresh_pane(area, lexer, rows, render):
        old = area.buffer.document
        old_row = old.cursor_position_row
        name = rows[old_row] if old_row < len(rows) else None
        offset = old_row - rows.index(name) if name is not None else 0
        text = lexer.update(render())
        doc = Document(text)
        row = min(old_row, doc.line_count - 1)
        if name is not None and name in rows:
            first = rows.index(name)
            last = len(rows) - 1 - rows[::-1].index(name)
            row = min(first + offset, last)
        cursor = doc.translate_row_col_to_index(row, old.cursor_position_col)
        area.buffer.set_document(Document(text, cursor), bypass_readonly=True)

    def refresh():
        nonlocal was_showing_hierarchy
        width = app.output.get_size().columns
        status['last_width'] = width
        if menu_name is not None:
            menu_float.left = hierarchy_width() + 1 if side_by_side() else 0
        if showing_hierarchy():
            refresh_pane(hierarchy, hierarchy_lexer, row_modules, lambda: console.hierarchy_lines(row_modules))
        if showing_wave():
            wave_width = width - hierarchy_width() - 1 if side_by_side() else width
            refresh_pane(wave, wave_lexer, row_signals,
                         lambda: console.render_lines(max(1, wave_width - 1), row_signals=row_signals))
        if maximized() and (app.layout.has_focus(wave) or app.layout.has_focus(hierarchy)):
            app.layout.focus(log)
        elif app.layout.has_focus(wave) and (not showing_wave() or showing_hierarchy() and not was_showing_hierarchy):
            app.layout.focus(hierarchy)
        elif app.layout.has_focus(hierarchy) and not showing_hierarchy():
            app.layout.focus(wave)
        was_showing_hierarchy = showing_hierarchy()
        app.invalidate()
    def resize(app):
        if not status['busy'] and app.output.get_size().columns!=status['last_width']: refresh()

    def show_pause():
        nonlocal pause_message, previous_focus
        if console.last_pause:
            previous_focus = app.layout.current_control
            pause_message = console.last_pause
            app.layout.focus(pause_control)

    def dispatch(line):
        if status['busy'] or menu_name is not None or pause_message: return
        status['busy'] = True
        command = line.lower().split(maxsplit=1)[:1]
        # Toggling the log after opening help should retain the reading position.
        if command != ['maximize']:
            put(log, '> ' + line, True)
        app.invalidate()

        def work():
            try: out=console.execute_many(line)
            except EOFError:
                app.loop.call_soon_threadsafe(app.exit); return
            except BaseException as e: out='Error: '+str(e)
            def done():
                status['busy']=False
                if out and not out.startswith(('ticks ', 'Design hierarchy  |')):
                    put(log, out, True, start_at_output=command == ['help'])
                elif console.last_pause:
                    put(log,console.last_pause,True)
                refresh()
                show_pause()
            app.loop.call_soon_threadsafe(done)
        threading.Thread(target=work,daemon=True).start()
    def accept(buf):
        if status['busy']: return True
        dispatch(buf.text); return False
    entry.buffer.accept_handler=accept
    for key,line in [('f2','scroll left'),('f3','scroll right'),('f4','zoom in'),('f5','zoom out'),('f7','tail'),('f8','help'),('f9','colors toggle'),('f10','ruler toggle'),('f11','hierarchy toggle'),('f12','maximize toggle')]:
        def bind(key,line):
            @bindings.add(key)
            def handler(event): dispatch(line)
        bind(key,line)
    @bindings.add('f6')
    def cycle(event): dispatch('speed '+str(1 if console.v.speed==8 else console.v.speed*2))
    @bindings.add('c-w', filter=~(choosing | editing | showing_pause))
    def focus(event): event.app.layout.focus_next()
    @bindings.add('s-tab', filter=~(choosing | editing | showing_pause))
    def previous(event): event.app.layout.focus_previous()
    @bindings.add('c-q')
    def quit_app(event):
        if not status['busy']: event.app.exit()
    content = VSplit([
        ConditionalContainer(hierarchy, filter=showing_hierarchy),
        ConditionalContainer(Window(width=1, char='│'), filter=side_by_side),
        ConditionalContainer(wave, filter=showing_wave),
    ])
    panes = HSplit([Window(FormattedTextControl(header),height=1),
                    ConditionalContainer(content, filter=~maximized),
                    ConditionalContainer(Window(height=1,char='─'), filter=~maximized), log, entry])
    menu_float = Float(popup, width=43, left=0, top=0)
    root = FloatContainer(panes, [menu_float, Float(pause_popup, width=56)])
    layout=Layout(root,focused_element=entry)
    app=Application(layout=layout,key_bindings=bindings,full_screen=True,mouse_support=True,before_render=resize)
    def start():
        if startup_log:
            put(log, '\n'.join(startup_log), True)
        refresh()
        show_pause()

    app.run(pre_run=start)

def _pairs(items):
    out={}
    for item in items:
        k,sep,v=item.partition('=')
        if not sep or not k: raise ValueError(f'Expected NAME=VALUE: {item}')
        out[k]=v
    return out

def main(argv=None):
    p=argparse.ArgumentParser(description='Interactive replayable RTL simulation',
                              epilog=STARTUP_HELP, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub=p.add_subparsers(dest='action',required=True)
    load=sub.add_parser('load', help='compile HDL and open a session', epilog=STARTUP_HELP,
                        formatter_class=argparse.RawDescriptionHelpFormatter)
    load.add_argument('sources',nargs='+'); load.add_argument('--top'); load.add_argument('--backend',choices=SIMULATOR_EXECUTABLES); load.add_argument('--root'); load.add_argument('--tick-ps',type=int,default=1000); load.add_argument('--seed',type=int,default=1)
    load.add_argument('-I','--include',action='append',default=[]); load.add_argument('--asset',action='append',default=[]); load.add_argument('-D','--define',action='append',default=[]); load.add_argument('--parameter',action='append',default=[]); load.add_argument('--direction',action='append',default=[]); load.add_argument('--env',action='append',default=[]); load.add_argument('--build-arg',action='append',default=[]); load.add_argument('--test-arg',action='append',default=[]); load.add_argument('--plusarg',action='append',default=[])
    restore = sub.add_parser('restore', help='resume a saved run bundle', epilog=STARTUP_HELP,
                             formatter_class=argparse.RawDescriptionHelpFormatter)
    for q in (load, restore):
        if q is restore: q.add_argument('file'); q.add_argument('--allow-divergence',action='store_true')
        mode = q.add_mutually_exclusive_group()
        mode.add_argument('--tui', action='store_true', help='open the full-screen UI')
        mode.add_argument('--batch', action='store_true', help='exit at the end of --script without opening a UI')
        q.add_argument('--script', type=Path, help='run FILE, then open the REPL or --tui unless the script quits')
        q.add_argument('--timeout', type=float, default=120)
    view=sub.add_parser('view'); view.add_argument('file'); view.add_argument('--start',type=int); view.add_argument('--zoom',type=int); view.add_argument('--magnify',type=int); view.add_argument('--signals',nargs='+'); view.add_argument('--columns',type=int); view.add_argument('--height',type=int); view.add_argument('--format'); view.add_argument('--colors',choices=['on','off'])
    export=sub.add_parser('export'); export.add_argument('file'); export.add_argument('output'); export.add_argument('--start',type=int,default=0); export.add_argument('--end',type=int); export.add_argument('--signals',nargs='+')
    a=p.parse_args(argv)
    if a.action in ('load', 'restore') and a.batch and a.script is None:
        p.error('--batch requires --script')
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
                if a.signals is None and view_state.get('visible_only'):
                    names = visible_ports(trace.signals)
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
            invocation = {'argv': list(sys.argv[1:] if argv is None else argv), 'cwd': str(Path.cwd())}
            if s.invocation is None:
                s.invocation = invocation
            s.record_audit('invocation', **invocation)
            s.branch_dir = Path.cwd() / 'branches'
            console=Console(s)
            for w in s.warnings: print('Warning: '+w,file=sys.stderr)
            startup_log = []
            if a.script:
                for number, line in enumerate(a.script.read_text().splitlines(), 1):
                    if not line.strip():
                        continue
                    try:
                        out = console.execute(line)
                    except EOFError:
                        if startup_log:
                            print('\n'.join(startup_log))
                        return 0
                    except Exception as error:
                        raise ValueError(f'{a.script}:{number}: {error}') from error
                    if a.tui:
                        startup_log.append('> ' + line)
                        if out and not out.startswith(('ticks ', 'Design hierarchy  |')):
                            startup_log.append(out)
                    elif out:
                        print(out)
                    if console.last_pause:
                        break
            if a.tui:
                tui(console, startup_log=startup_log)
            elif not a.batch:
                repl(console)
        return 0
    except Exception as e: print(str(e),file=sys.stderr); return 1

if __name__=='__main__': sys.exit(main())

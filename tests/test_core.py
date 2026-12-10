"""Deterministic test double for session mechanics; not a production HDL simulator."""
import json
import zipfile
from pathlib import Path
import pytest
from rtl_lab import Session, Project, Cursor, Trace, Viewport
from rtl_lab.cli import Console
from rtl_lab.backend import BackendError
from rtl_lab.stimulus import Stimulus

class FakeBackend:
    instances=[]
    def __init__(self,project,files,timeout):
        if b'BROKEN' in files['counter.sv']: raise BackendError('bad RTL')
        self.closed=False; self.t=0; self.stimulus=Stimulus(project['seed']); self.value={'clk':'0','rst':'0','en':'0','count':'0000','next_count':'0001'}
        self.increment=2 if b'PLUS2' in files['counter.sv'] else 1
        self.initial={'signals':{n:{'kind':'logic','width':1 if n in ('clk','rst','en') else 4,'direction':'input' if n in ('clk','rst','en') else 'output' if n=='count' else 'internal','visible':True,'writable':n in ('clk','rst','en')} for n in self.value},'values':dict(self.value),'warnings':[]}
        self.instances.append(self)
    def request(self,c):
        op=c['op']
        if op in ('set', 'periodic', 'stop', 'schedule'):
            self.stimulus.command(c, self.t)
        elif op=='run':
            changes=[]
            for _ in range(c['ticks']):
                before=dict(self.value); self.t+=1
                self.value.update(self.stimulus.writes(self.t, before))
                if before['clk']=='0' and self.value['clk']=='1':
                    q=int(self.value['count'],2)
                    if self.value['rst']=='1': q=0
                    elif self.value['en']=='1': q=(q+self.increment)%16
                    self.value['count']=f'{q:04b}'
                self.value['next_count']=f'{(int(self.value["count"],2)+self.increment)%16:04b}'
                diff={n:v for n,v in self.value.items() if before[n]!=v}
                if diff: changes.append([self.t,diff])
            return {'ok':True,'time':self.t,'changes':changes,'values':dict(self.value)}
        return {'ok':True,'time':self.t}
    def close(self,graceful=True): self.closed=True
    def logs(self): return 'fake simulator log'

@pytest.fixture
def session(tmp_path):
    (tmp_path/'counter.sv').write_text('counter')
    with Session.load(tmp_path/'counter.sv',backend_factory=FakeBackend) as s: yield s

def stimulate(s):
    s.set('rst',1); s.set('en',0); s.periodic('clk',2); s.run(5); s.set('rst',0); s.set('en',1); s.run(20)

def test_replay_undo_redo(session):
    s=session; stimulate(s); initial=s.trace.as_dict(); assert s.time==25; assert s.get('count')=='0101'
    assert s.replay(); s.undo(); assert s.time==5; s.redo(); assert s.trace.as_dict()==initial

def test_partial_seek_and_branch(session):
    s=session; stimulate(s); s.seek_time(12); assert s.cursor==Cursor(6,7); assert s.time==12
    q=s.get('count'); s.redo(); assert s.time==25; s.seek_time(12); assert s.get('count')==q
    s.set('en',0); assert not s.can_redo; assert s.journal[6]=={'op':'run','ticks':7}; assert s.audit[-2]['op']=='branch'
    s.run(10); assert s.get('count')==q

def test_partial_undo(session):
    stimulate(session)
    session.seek_time(8)
    session.seek_time(10)
    session.undo()
    assert session.time == 8 and session.cursor == Cursor(6, 3)
    session.undo()
    assert session.time == 25 and session.cursor == Cursor(7)
    session.redo(2)
    assert session.time == 10 and session.cursor == Cursor(6, 5)

def test_pending_and_periodic_restore(session,tmp_path):
    s=session; stimulate(s); s.set('en',0); f=s.save(tmp_path/'run.rtlrun')
    with Session.restore(f,backend_factory=FakeBackend) as r:
        assert r.time==25; assert r.get('en')=='1'; r.run(10); assert r.get('en')=='0'; assert r.get('count')=='0101'; assert r.replay()
    t,ps,_=Session.read_trace(f); assert t.end==25 and ps==1000

def test_rebuild_transaction(session,tmp_path):
    s=session; stimulate(s); orig=s.backend; trace=s.trace.as_dict()
    (tmp_path/'counter.sv').write_text('BROKEN')
    with pytest.raises(BackendError): s.rebuild()
    assert s.backend is orig and not orig.closed and s.trace.as_dict()==trace
    (tmp_path/'counter.sv').write_text('PLUS2'); assert not s.rebuild(); assert orig.closed; assert s.get('count')=='1010'

def test_trace_export_and_slice(session,tmp_path):
    stimulate(session); t=session.trace; sl=t.slice(4,16,['clk','count']); assert sl.end==12; assert sl.value('clk',0)==t.value('clk',4); assert sl.value('count',12)==t.value('count',16)
    for ext in ['csv','json','vcd']:
        p=session.export(tmp_path/f'out.{ext}',start=4,end=16,names=['clk','count']); assert p.stat().st_size>0
    d=json.loads((tmp_path/'out.json').read_text()); assert d['origin_tick']==4 and d['tick_ps']==1000
    vcd=(tmp_path/'out.vcd').read_text(); assert '$timescale 1ps $end' in vcd and '#12000' in vcd

def test_viewport_and_console(session,tmp_path):
    s=session; stimulate(s); c=Console(s); c.v.columns=8; c.v.tail(s.time); c.v.speed=8; c.v.scroll(-1,s.time); assert c.v.start==10
    c.v.zoom(1,s.time); assert c.v.ticks_per_column==2
    assert 'count' in c.execute('watch clk count'); c.execute('select 3 8'); c.execute(f'export "{tmp_path}/slice.json"'); c.execute(f'save "{tmp_path}/view.rtlrun"')
    _,_,view=Session.read_trace(tmp_path/'view.rtlrun'); assert view['watched']==['clk','count'] and view['selection']==[3,8]

def test_reject_bad_stimulus(session):
    with pytest.raises(ValueError): session.set('count',1)
    with pytest.raises(ValueError): session.set('clk',2)
    with pytest.raises(ValueError): session.periodic('clk',0)
    with pytest.raises(ValueError): session.run(-1)
    assert session.journal==[]

def test_integrity_and_portability(session,tmp_path):
    stimulate(session); f=session.save(tmp_path/'run.rtlrun')
    with zipfile.ZipFile(f) as z: entries={n:z.read(n) for n in z.namelist()}
    entries['sources/counter.sv']=b'changed'; out=tmp_path/'bad.rtlrun'
    with zipfile.ZipFile(out,'w') as z:
        for n,b in entries.items(): z.writestr(n,b)
    with pytest.raises(ValueError,match='hashes'): Session.restore(out,backend_factory=FakeBackend)
    with pytest.raises(ValueError): Project(['../outside.sv'],'counter')

def test_unknown_states_and_bus_export(tmp_path):
    tr=Trace({'top.x':{'width':4,'kind':'logic'},'top.z':{'width':1,'kind':'logic'}})
    tr.append(0,{'top.x':'10XZ','top.z':'Z'}); tr.append(2,{'top.x':'10XZ','top.z':'1'}); tr.export(tmp_path/'unknown.vcd',tick_ps=10)
    v=(tmp_path/'unknown.vcd').read_text(); assert 'b10xz' in v and '#20' in v


def test_edge_triggers_pause_resume_and_replay(session, tmp_path):
    s = session
    s.add_trigger('clk', 'rise', 'pause', 'breakpoint')
    s.add_trigger('clk', 'both', 'log', 'edges')
    s.periodic('clk', 2)
    result = s.run(7)
    assert s.time == 3 and result['remaining'] == 4
    assert [hit['name'] for hit in result['paused']] == ['breakpoint']
    assert s.journal[-1] == {'op': 'run', 'ticks': 3, 'requested': 7}
    assert s.get('clk') == '1'
    assert 'edges' not in s.signals

    s.clear_trigger('breakpoint')
    assert 'breakpoint' not in s.triggers.active and s.triggers.remaining == 4
    assert s.trace.events[0]['tick'] == 3
    bundle = s.save(tmp_path / 'triggers.rtlrun')
    with Session.restore(bundle, backend_factory=FakeBackend) as restored:
        assert restored.triggers == s.triggers
        assert restored.trace.events == s.trace.events

    result = s.continue_run()
    assert s.time == 7 and result['remaining'] == 0
    assert [(hit['tick'], hit['edge']) for hit in s.trace.events if hit['name'] == 'edges'] == [
        (3, 'rise'), (5, 'fall'), (7, 'rise')]
    assert s.triggers.active['breakpoint']['tick'] == 7

    # A fresh run clears the latch while preserving events and their marks.
    s.run(1)
    assert not s.triggers.active and not s.triggers.remaining
    assert len([entry for entry in s.audit if entry['op'] == 'trigger_hit']) == 5
    assert s.replay()
    s.seek_time(2)
    assert not s.trace.events and not s.triggers.active
    s.seek_time(8)
    assert len(s.trace.events) == 5
    rows = Viewport(columns=12, follow=False).render(s.trace).splitlines()
    log_row = next(row for row in rows if row.startswith('^ edges'))
    assert [i for i, ch in enumerate(log_row[25:]) if ch == '^'] == [3, 5, 7]


def test_trigger_on_settled_edges_and_new_run(session):
    s = session
    c = Console(s)
    c.execute('trigger add clk fall pause')
    c.execute('set clk 1')
    c.execute('run 2')
    assert not s.trace.events
    c.execute('set clk X')
    c.execute('run 1')
    c.execute('set clk 0')
    c.execute('run 1')
    assert not s.trace.events  # Unknown-to-low is not a falling edge.
    c.execute('set clk 1')
    c.execute('run 1')
    c.execute('set clk 0')
    assert 'Paused at tick 6' in c.execute_many('run 10\nrun 2')
    assert s.time == 6 and s.triggers.remaining == 9
    assert 'Triggered at tick 6' in c.execute('trigger status clk')
    c.execute('run 2')
    assert s.time == 8 and s.triggers.remaining == 0
    assert 'Armed' in c.execute('trigger status clk')
    c.execute('trigger remove clk')
    assert 'Tick 6' in c.execute('trigger history clk')
    assert 'Removed' in c.execute('trigger status clk')



@pytest.mark.parametrize(('installed', 'explicit', 'expected'), [
    ({'ghdl', 'nvc'}, None, 'ghdl'),
    ({'nvc'}, None, 'nvc'),
    ({'ghdl', 'nvc'}, 'nvc', 'nvc'),
    ({'nvc'}, 'ghdl', 'ghdl'),
])
def test_vhdl_backend_selection(monkeypatch, tmp_path, installed, explicit, expected):
    def which(name, *, path=None):
        assert path == '/simulators'
        return f'/simulators/{name}' if name in installed else None

    monkeypatch.setattr('rtl_lab.session.shutil.which', which)
    project, _ = Project.from_files(tmp_path / 'counter.vhdl', backend=explicit,
                                    environment={'PATH': '/simulators'})
    assert project.backend == expected



def test_branch_archives_tip_and_logs_the_fork(session, tmp_path):
    s = session
    s.invocation = {'argv': ['load', 'counter.sv', '--top', 'counter'], 'cwd': str(tmp_path)}
    c = Console(s)
    c.execute('# baseline before navigation')
    stimulate(s)
    original = s.trace.as_dict()
    c.execute('goto 8')
    c.execute('view')
    assert not s.branch_dir.exists()
    reply = c.execute('set en 0')
    archive, = s.branch_dir.glob('*.rtlrun')
    assert str(archive) in reply and reply.startswith('# Previous run archived')
    assert str(archive) in c.execute('logs')
    with zipfile.ZipFile(archive) as bundle:
        manifest = json.loads(bundle.read('run.json'))
    assert manifest['invocation'] == s.invocation
    assert manifest['branch']['tick'] == 8 and manifest['branch']['tip_tick'] == 25
    assert manifest['branch']['command']['op'] == 'set'
    assert any(e.get('comment') == 'baseline before navigation' and e.get('at')
               for e in manifest['audit'])
    assert any(e.get('text') == 'goto 8' and e['tick'] == 25 for e in manifest['audit'])
    with Session.restore(archive, backend_factory=FakeBackend) as restored:
        assert restored.time == 25 and restored.trace.as_dict() == original
    assert s.time == 8 and not s.can_redo
    c.execute('run 1')
    assert list(s.branch_dir.glob('*.rtlrun')) == [archive]


def test_failed_branch_archive_keeps_current_cursor_and_future(session, tmp_path):
    stimulate(session)
    session.seek_time(8)
    blocked = tmp_path / 'not-a-directory'
    blocked.write_text('keep')
    session.branch_dir = blocked
    with pytest.raises(FileExistsError):
        session.set('en', 0)
    assert session.time == 8 and session.can_redo
    session.undo()
    assert session.time == 25


def test_run_until_checkpoint_watch_and_runout(session):
    s = session
    c = Console(s)
    assert c.execute('runout') == 'Runout: 5000 ticks'
    assert c.execute('run until 2') == 'Reached checkpoint at tick 2.'
    assert c.execute('run until 10 runout 3') == 'Runout reached at tick 5.'
    assert c.execute('runout 6') == 'Runout: 6 ticks'
    with pytest.raises(ValueError, match='before the current tick'):
        c.execute('run until 4')
    with pytest.raises(ValueError, match='No watches'):
        c.execute('run until watch')
    c.execute('trigger add clk rise log rising')
    c.execute('trigger add clk fall pause falling')
    c.execute('periodic clk 2')
    assert c.execute('run until watch rising') == 'Watch hit at tick 8: rising (rise).'
    assert s.journal[-1]['ticks'] == 3 and s.journal[-1]['runout'] == 6
    assert not c.last_pause
    assert 'Paused at tick 10' in c.execute('run until watch rising')
    assert s.triggers.remaining == 4
    assert s.triggers.until == {'watch': 'rising'}
    assert s.replay()
    assert c.execute('continue') == 'Watch hit at tick 12: rising (rise).'
    assert s.triggers.remaining == 0
    assert c.execute('run until watch') == 'Watch hit at tick 14: falling (fall).'
    assert c.last_pause and s.triggers.remaining == 0


def test_scheduled_overrides_replay_and_restore(session, tmp_path):
    s = session
    c = Console(s)
    c.execute('set rst 1')
    assert c.execute('SET EVENT AT 3 [set rst 0] FOR 3').endswith('tick 3 through 5')
    c.execute('set event from 4 to 4 set rst 1')
    c.execute('set event from 3 to 7 periodic en 2 1 0')
    c.execute('set event at 5 periodic clk 2 1 0')
    c.execute('run until 4')
    path = s.save(tmp_path / 'scheduled.rtlrun')
    with Session.restore(path, backend_factory=FakeBackend) as restored:
        restored.run_until(checkpoint=9)
        assert restored.trace.changes['rst'] == [[0, '0'], [1, '1'], [3, '0'], [4, '1'], [5, '0'], [6, '1']]
        assert restored.trace.changes['en'] == [[0, '0'], [3, '1'], [5, '0'], [7, '1'], [8, '0']]
        assert restored.trace.changes['clk'] == [[0, '0'], [5, '1'], [7, '0'], [9, '1']]
        assert restored.replay()
        restored.stop('clk')
        restored.run(3)
        assert restored.get('clk') == '1'
        restored.seek_time(6)
        assert restored.get('rst') == '1' and restored.get('en') == '0'
        restored.undo()
        assert restored.time == 12


def test_scheduled_periodic_restores_background_clock_phase(session):
    s = session
    s.periodic('clk', 2)
    s.schedule_periodic('clk', 1, 1, 0, start=4, duration=4)
    s.run(10)
    assert s.trace.changes['clk'] == [[0, '0'], [3, '1'], [5, '0'], [6, '1'], [7, '0'], [8, '1'], [9, '0']]
    journal = list(s.journal)
    with pytest.raises(ValueError, match='after the current tick'):
        s.schedule_set('clk', 1, start=10, duration=1)
    with pytest.raises(ValueError, match='at or after its start'):
        s.schedule_set('clk', 1, start=12, end=11)
    with pytest.raises(ValueError, match='require a duration'):
        s.schedule_set('clk', 1, start=12)
    assert s.journal == journal


@pytest.mark.parametrize('tui', [False, True])
def test_startup_script_hands_warmed_session_to_ui(monkeypatch, session, tmp_path, tui):
    from rtl_lab import cli

    script = tmp_path / 'warmup.commands'
    script.write_text('# warmup\nset rst 1\nset event at 8 set rst 0 for 2\nrun until 5\n')
    monkeypatch.setattr(cli.Session, 'load', lambda *args, **kwargs: session)
    opened = []

    def open_ui(console, *, startup_log=()):
        opened.append(console.s.time)
        assert console.s.get('rst') == '1'
        if tui:
            assert 'Reached checkpoint at tick 5.' in startup_log
        console.execute('run until 8')
        assert console.s.get('rst') == '0'

    monkeypatch.setattr(cli, 'tui' if tui else 'repl', open_ui)
    flags = ['--tui'] if tui else []
    assert cli.main(['load', 'counter.sv', '--script', str(script), *flags]) == 0
    assert opened == [5]


def test_restore_startup_script_stops_at_pause(monkeypatch, session, tmp_path):
    from rtl_lab import cli

    session.periodic('clk', 2)
    session.add_trigger('clk', 'rise', 'pause', 'edge')
    session.run(1)
    script = tmp_path / 'pause.commands'
    script.write_text('run 10\nrun 1\n')
    monkeypatch.setattr(cli.Session, 'restore', lambda *args, **kwargs: session)
    opened = []

    def open_ui(console, *, startup_log):
        opened.append(console.s.time)
        assert console.last_pause in startup_log
        assert '> run 1' not in startup_log
        assert console.s.triggers.remaining == 8

    monkeypatch.setattr(cli, 'tui', open_ui)
    assert cli.main(['restore', 'counter.rtlrun', '--script', str(script), '--tui']) == 0
    assert opened == [3]


@pytest.mark.parametrize(('flags', 'quit'), [(['--batch'], ''), (['--tui'], 'quit\n')])
def test_startup_script_can_save_and_exit(monkeypatch, session, tmp_path, flags, quit):
    from rtl_lab import cli

    script = tmp_path / 'batch.commands'
    bundle = tmp_path / 'saved.rtlrun'
    script.write_text(f'run 4\nsave "{bundle}"\n{quit}')
    monkeypatch.setattr(cli.Session, 'load', lambda *args, **kwargs: session)

    def unexpected_ui(*args, **kwargs):
        pytest.fail('Script should have exited without opening an interface')

    monkeypatch.setattr(cli, 'tui', unexpected_ui)
    monkeypatch.setattr(cli, 'repl', unexpected_ui)
    assert cli.main(['load', 'counter.sv', '--script', str(script), *flags]) == 0
    trace, _, _ = Session.read_trace(bundle)
    assert trace.end == 4


def test_command_help_has_examples_and_startup_guidance(session):
    from rtl_lab.cli_help import COMMANDS

    console = Console(session)
    assert 'help COMMAND' in console.execute('help')
    for command in COMMANDS:
        assert 'Examples' in console.execute(f'help {command}')
    assert '5000 ticks' in console.execute('help run until')
    assert 'for 5' in console.execute('help set event')
    assert '--batch' in console.execute('help script')
    assert 'F12' in console.execute('help maximize')
    with pytest.raises(ValueError, match='No help for'):
        console.execute('help nonsense')


@pytest.mark.parametrize('args', [[], ['load'], ['restore']])
def test_cli_help_explains_startup_and_batch(args, capsys):
    from rtl_lab.cli import main

    with pytest.raises(SystemExit) as result:
        main([*args, '--help'])
    assert result.value.code == 0
    output = capsys.readouterr().out
    assert '--script warmup.commands --tui' in output
    assert '--batch' in output and 'quit to save and exit' in output


def test_seeded_random_events_survive_overlap_and_restore(session, tmp_path):
    s = session
    c = Console(s)
    c.execute('set event at 1 set en RANDOM 0:3 1:7 for 4000')
    c.execute('set event from 100 to 120 set en Z')
    assert s.journal[0]['action']['weights'] == [3, 7]
    s.run(110)
    bundle = s.save(tmp_path / 'random.rtlrun')
    s.run(3891)
    assert s.time == 4001
    assert all(s.trace.value('en', tick) == 'Z' for tick in range(100, 121))
    assert s.trace.value('en', 4001) == '0'
    ones = sum(s.trace.value('en', tick) == '1' for tick in range(121, 4001))
    assert .66 < ones / 3880 < .74
    assert s.replay()

    with Session.restore(bundle, backend_factory=FakeBackend) as restored:
        restored.run_until(checkpoint=4001)
        assert restored.trace.as_dict() == s.trace.as_dict()


def test_random_lists_and_weight_validation(session):
    s = session
    c = Console(s)
    c.execute('set event from 1 to 2400 set en RANDOM 0 0 0 1 1')
    c.execute('SET EVENT AT 2401 [set en RANDOM 0 1 x z u] FOR 80')
    s.run(2481)
    ones = sum(s.trace.value('en', tick) == '1' for tick in range(1, 2401))
    assert .36 < ones / 2400 < .44
    assert {s.trace.value('en', tick) for tick in range(2401, 2481)} == {'0', '1', 'X', 'Z', 'U'}
    journal = list(s.journal)
    for expression, error in [
        ('RANDOM 0:40 1:61', 'at most 100'),
        ('RANDOM 0:-1 1:90', 'nonnegative'),
        ('RANDOM 0:0 1:0', 'more than 0'),
        ('RANDOM 0:30 1', 'every RANDOM choice'),
        ('RANDOM_VALUES X 1', 'must be an integer'),
        ('RANDOM_RANGES 2 1', 'LOW must be at or below HIGH'),
        ('RANDOM_RANGES 0 2', 'does not fit unsigned 1 bits'),
    ]:
        with pytest.raises(ValueError, match=error):
            c.execute(f'set event at 2482 set en {expression} for 2')
    assert s.journal == journal

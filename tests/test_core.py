"""Deterministic test double for session mechanics; not a production HDL simulator."""
import json
import zipfile
from pathlib import Path
import pytest
from rtl_lab import Session, Project, Cursor, Trace, Viewport
from rtl_lab.cli import Console
from rtl_lab.backend import BackendError

class FakeBackend:
    instances=[]
    def __init__(self,project,files,timeout):
        if b'BROKEN' in files['counter.sv']: raise BackendError('bad RTL')
        self.closed=False; self.t=0; self.pending={}; self.clocks={}; self.value={'clk':'0','rst':'0','en':'0','count':'0000','next_count':'0001'}
        self.increment=2 if b'PLUS2' in files['counter.sv'] else 1
        self.initial={'signals':{n:{'kind':'logic','width':1 if n in ('clk','rst','en') else 4,'direction':'input' if n in ('clk','rst','en') else 'output' if n=='count' else 'internal','visible':True,'writable':n in ('clk','rst','en')} for n in self.value},'values':dict(self.value),'warnings':[]}
        self.instances.append(self)
    def request(self,c):
        op=c['op']; n=c.get('name')
        if op=='set': self.clocks.pop(n,None); self.pending[n]=c['value']
        elif op=='periodic': self.clocks[n]=[self.t+1+c['half'],c['half'],c['low'],c['high'],False]; self.pending[n]=c['low']
        elif op=='stop': self.clocks.pop(n,None); self.pending.pop(n,None)
        elif op=='run':
            changes=[]
            for _ in range(c['ticks']):
                before=dict(self.value); self.t+=1
                for n,p in self.clocks.items():
                    if self.t==p[0]: p[0]+=p[1]; p[4]=not p[4]; self.pending[n]=p[3] if p[4] else p[2]
                self.value.update(self.pending); self.pending.clear()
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

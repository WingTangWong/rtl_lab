"""Optional real-HDL smoke tests. Run on a system with these tools installed."""
from pathlib import Path
import importlib.util
import shutil
import pytest
from rtl_lab import Session

HERE=Path(__file__).resolve().parent.parent/'examples'
@pytest.mark.parametrize('backend,exe,ext',[('icarus','iverilog','sv'),('verilator','verilator','sv'),('ghdl','ghdl','vhd'),('nvc','nvc','vhd')])
def test_native_counter(backend,exe,ext,tmp_path):
    if not shutil.which(exe) or importlib.util.find_spec('cocotb') is None: pytest.skip(f'{exe}/cocotb not installed')
    # Exercise automatic port directions on NVC. The other smoke cases
    # also run on systems where their metadata tools are unavailable.
    directions = {} if backend == 'nvc' else {'clk':'input','rst':'input','en':'input','count':'output'}
    with Session.load(HERE/'counter'/f'counter.{ext}',backend=backend,directions=directions) as s:
        assert s.signals['count']['direction']=='output'
        s.set('rst',1); s.set('en',0); s.periodic('clk',5); s.run(10); assert s.get('count')=='0000'
        s.set('rst',0); s.set('en',1); s.run(40); assert s.get('count')=='0100'
        assert s.replay(); s.seek_time(30); assert s.get('count')=='0010'; s.redo(); assert s.get('count')=='0100'
        raw=tmp_path/('full'+{'icarus':'.fst','verilator':'.vcd','ghdl':'.ghw','nvc':'.fst'}[backend]); s.export_native(raw); assert raw.stat().st_size>0
        f=s.save(tmp_path/'run.rtlrun')
        with Session.restore(f) as restored: assert restored.trace.as_dict()==s.trace.as_dict()

        s.add_trigger('clk', 'fall', 'pause', 'clock_break')
        paused = s.run(3)
        assert s.time == 51 and paused['remaining'] == 2
        assert paused['paused'][0]['edge'] == 'fall' and s.get('clk') == '0'
        s.clear_trigger('clock_break')
        s.continue_run()
        assert s.time == 53 and not s.triggers.active
        assert s.trace.events[0]['tick'] == 51

        s.add_trigger('clk', 'rise', 'log', 'next_rise')
        s.schedule_set('rst', 1, start=54, duration=4)
        watched = s.run_until(watch='next_rise', runout=20)
        assert watched['reason'] == 'watch' and s.time == 56 and s.get('count') == '0000'
        assert s.run_until(checkpoint=58)['reason'] == 'checkpoint'
        assert s.get('rst') == '0' and s.replay()



@pytest.mark.parametrize(('backend', 'ext', 'exe'), [('icarus', 'sv', 'iverilog'), ('nvc', 'vhd', 'nvc')])
def test_tick_tock_hierarchy(backend, ext, exe):
    from rtl_lab.cli import Console

    if not shutil.which(exe) or importlib.util.find_spec('cocotb') is None:
        pytest.skip(f'{exe}/cocotb not installed')
    if ext == 'sv' and importlib.util.find_spec('pyslang') is None:
        pytest.skip('pyslang not installed')
    names = ('tick_tock_clock', 'tick_tock_counter', 'tick_tock_overflows', 'tick_tock')
    files = [HERE / 'tick_tock' / f'{name}.{ext}' for name in names]
    with Session.load(files, backend=backend, top='tick_tock') as session:
        console = Console(session)
        diagram = console.execute('hierarchy')
        assert f'▾ u_counter · tick_tock_counter  (tick_tock_counter.{ext})' in diagram
        assert 'u_clock.q ── q ──▶ tick_tock.q, u_counter.clk' in diagram
        assert 'u_counter.overflow ── overflow ──▶ tick_tock.overflow, u_overflows.overflow' in diagram
        assert 'en_n○ = ' in diagram and '──▷○── q_n' in diagram
        assert 'Internals' not in diagram
        console.execute_many('set rst_n 0\nset en_n 0\nrun 1\nset rst_n 1\nrun 11')
        live = console.execute('hierarchy')
        assert 'rst_n○ = 1 ──▶' in live
        assert live.count('count = 00000001') == 2
        console.execute('format hex')
        assert 'count = 0x01' in console.execute('hierarchy')
        assert 'Internals' in console.execute('hierarchy internals')
        folded = console.execute('hierarchy fold u_counter')
        assert '▸ u_counter' in folded and 'u_counter.overflow ── overflow' in folded


@pytest.mark.parametrize(('backend', 'exe', 'ext', 'unknown'), [
    ('icarus', 'iverilog', 'sv', 'X'),
    ('nvc', 'nvc', 'vhd', 'U'),
])
def test_random_bus_value_sources(backend, exe, ext, unknown, tmp_path):
    from rtl_lab.cli import Console

    if not shutil.which(exe) or importlib.util.find_spec('cocotb') is None:
        pytest.skip(f'{exe}/cocotb not installed')
    source = tmp_path / f'random_bus.{ext}'
    if backend == 'icarus':
        source.write_text('module random_bus(input logic [11:0] data, output wire [11:0] q); assign q = data; endmodule\n')
    else:
        source.write_text(
            'library ieee; use ieee.std_logic_1164.all;\n'
            'entity random_bus is port(data : in std_logic_vector(11 downto 0); '
            'q : out std_logic_vector(11 downto 0)); end;\n'
            'architecture rtl of random_bus is begin q <= data; end;\n'
        )
    with Session.load(source, backend=backend, directions={'data': 'input', 'q': 'output'}) as sim:
        console = Console(sim)
        console.execute_many(
            'set data 5\n'
            'set event at 2 set data RANDOM_VALUES 456 1241 9 33 for 80\n'
            'set event from 83 to 282 set data RANDOM_RANGES 120 123\n'
            'set event at 284 set data RANDOM 0:20 Z:30 U:50 for 100\n'
            'run until 384'
        )
        assert {int(sim.trace.value('q', tick), 2) for tick in range(2, 82)} == {456, 1241, 9, 33}
        assert {int(sim.trace.value('q', tick), 2) for tick in range(83, 283)} == {120, 121, 122, 123}
        assert {sim.trace.value('q', tick) for tick in range(284, 384)} == {'0' * 12, 'Z' * 12, unknown * 12}
        assert [sim.trace.value('q', tick) for tick in (82, 283, 384)] == ['000000000101'] * 3
        assert sim.replay()

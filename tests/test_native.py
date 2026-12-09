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
    with Session.load(HERE/f'counter.{ext}',backend=backend,directions=directions) as s:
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

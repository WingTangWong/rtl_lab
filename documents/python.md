# Python API

[Main README](../README.md) · [CLI Guide](cli.md) · **Python API** · [Simulation Workflows](simulation.md) · [Waveforms and Hierarchy](waveforms.md) · [Architecture and Validation](architecture.md) · [Changelog](changelog.md) · [Counter Example](../examples/counter/README.md) · [Tick Tock Example](../examples/tick_tock/README.md)

Import RTL Lab from Python 3.10 or newer. Use `Session` as a context manager to close the simulator when the block ends. Run these examples from the repository root.

## Load and drive a design

```python
from rtl_lab import Session, Cursor

with Session.load('examples/counter/counter.sv', backend='icarus') as sim:
    print(sim.signals)
    sim.set('rst', 1)
    sim.set('en', 0)
    sim.periodic('clk', half_period=5)
    sim.run(10)
    sim.set('rst', 0)
    sim.set('en', 1)
    sim.run(40)
    print(sim.time, sim.get('count'))
    assert sim.replay()
    sim.seek_time(30)
    print(sim.get('count'))
    sim.redo()
    sim.export('slice.csv', start=10, end=40, names=['clk','count'])
    sim.save('counter.rtlrun')

with Session.restore('counter.rtlrun') as sim:
    sim.run(10)
```

API methods: `load`, `set`, `set_bits`, `get`, `run`/`step`, `periodic`/`set_periodic`, `stop`, `undo`, `redo`, `seek`, `seek_time`, `rewind`, `replay`, `rebuild`, `save`, `restore`, `export`, `export_native`, `close`; properties `signals`, `values`, `time`, `trace`, `journal`, `cursor`, `audit`, `warnings`, `can_redo`. Values are logic strings or decimal integer strings, not silently coerced to Python booleans. Use explicit `0b` for binary numeric input or `set_bits` for exact bitstrings. Only known visible top-level inputs/inouts can be driven by default. Ports with uncertain direction remain unknown rather than guessed.

## Load multiple source files

List sources in build order. Include and asset paths are relative to the project root.

```python
with Session.load(['rtl/pkg.sv', 'rtl/top.sv'], root='.', top='top',
                  includes=['rtl/include'], assets=['rom.hex'],
                  defines={'FEATURE': 1}, parameters={'WIDTH': 8}) as sim:
    print(sim.signals)
```

The initial bundle captures these source bytes. Rebuild from edited original files with `sim.rebuild()`; after restoring a bundle, explicitly provide the source root when rebuilding against edited disk files.

## Schedule stimulus and run to a checkpoint

```python
from rtl_lab import Session

with Session.load('examples/counter/counter.sv') as sim:
    sim.set('rst', 0)
    sim.periodic('clk', half_period=5)
    sim.schedule_set('rst', 1, start=20, duration=7)
    sim.schedule_random('en', 'random', ['0:30', '1:70'], start=30, duration=20)
    result = sim.run_until(checkpoint=50, runout=100)
    print(result['reason'], sim.time)
```

Use `add_trigger` to define an edge watch and `run_until(watch='NAME')` to wait for its next hit. Use `continue_run()` to resume an interrupted run. The [simulation guide](simulation.md) explains event timing and weight rules.

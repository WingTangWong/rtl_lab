# Architecture and validation

[Main README](../README.md) · [CLI Guide](cli.md) · [Python API](python.md) · [Simulation Workflows](simulation.md) · [Waveforms and Hierarchy](waveforms.md) · **Architecture and Validation** · [Changelog](changelog.md) · [Counter Example](../examples/counter/README.md) · [Tick Tock Example](../examples/tick_tock/README.md)

RTL Lab runs each simulation in an isolated worker and reconstructs earlier state by replaying its journal.

## Internal layout

```text
rtl_lab/
├── session.py     # public module interface, journal, cursor, bundles
├── backend.py     # isolated runner process, socket protocol, full diagnostics
├── launch.py      # standard Cocotb runner, simulator flags, source metadata
├── worker.py      # resident Cocotb coroutine, signal handles, timing
├── stimulus.py    # periodic drives, scheduled overrides, seeded random draws
├── metadata.py    # static ports and compiler-reported connections
├── hierarchy.py   # terminal module boxes and net connections
├── wave.py        # sparse trace, viewport, CSV/JSON/VCD slice exports
├── cli.py         # prompt-toolkit REPL and TUI
└── cli_help.py    # command reference and examples
```

Architecture:

```text
 Python API / REPL / TUI
            |
       Session (journal, cursor, trace, bundle)
            |
       NativeBackend (JSON lines over loopback socket)
            |
       isolated launch process (Cocotb runner, metadata)
            |
       resident Cocotb test (simulator handles)
            |
       Icarus | Verilator | GHDL | NVC
```

The simulator compiles the HDL and performs every hardware operation. Metadata from PySlang, GHDL, or NVC annotates live handles and known missing declarations. There is no separate HDL lexer, simulator, VCD parser, unsafe FFI or custom command editor here. Runtime probes are observation filters on already exposed handles; changing the watch list does not restart the engine. Internal HDL variables/arrays/generate constructs can be unavailable due to optimization or simulator limitations. The initial implementation enumerates scalar logic, packed logic arrays, and integer handles; it is not a complete introspection or force/release engine. VHDL port directions for stimulus come from the top-level entity. The hierarchy view can also show direct VHDL connections reported by NVC. SV static metadata includes ordinary instance, variable and net declarations when the parser resolves them; not every declaration is represented.

The package pins Cocotb to the 2.0 series because its runner API is experimental.

## Test and validation status

```sh
python -m pytest -q
python -m pytest -q tests/test_native.py
```

Core tests cover replay, navigation, branch archives, waveform display, triggers, startup scripts, and scheduled stimulus. The 0.1.6 suite passed 50 tests on macOS, including native tests with Icarus, Verilator, and NVC. The GHDL case was skipped because GHDL was unavailable. Native random-stimulus tests verify bus values and replay with Icarus and NVC.

The deliberately conservative initial implementation samples every signal every tick. This is appropriate for educational designs but not optimized for large designs or millisecond runs at picosecond precision. Undo currently restarts and recompiles rather than using simulator-specific native checkpoints. Native backends, parser coverage, TUI focus behavior, and raw trace output must be exercised on the target host before calling this production ready.

References: [Cocotb 2.0.1 runner](https://docs.cocotb.org/en/v2.0.1/runner.html), [Cocotb handle API](https://docs.cocotb.org/en/v2.0.1/library_reference.html), [Slang](https://sv-lang.com/user-manual.html), [GHDL command reference](https://ghdl.github.io/ghdl/using/CommandReference.html), [NVC](https://www.nickg.me.uk/nvc/), [prompt-toolkit](https://python-prompt-toolkit.readthedocs.io/).

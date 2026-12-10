# Command-line guide

[Main README](../README.md) · **CLI Guide** · [Python API](python.md) · [Simulation Workflows](simulation.md) · [Waveforms and Hierarchy](waveforms.md) · [Architecture and Validation](architecture.md) · [Changelog](changelog.md) · [Counter Example](../examples/counter/README.md) · [Tick Tock Example](../examples/tick_tock/README.md)

Load HDL from a shell, then drive and inspect the simulation in the REPL or the full-screen TUI. Run the examples from the repository root.

## First run

```sh
rtl-lab load examples/counter/counter.sv --tui
```

By default, `.sv` and `.v` use Icarus. VHDL files (`.vhd` and `.vhdl`) use GHDL if it is on `PATH`, then fall back to NVC. The top module or entity defaults to the first source's filename stem. Use `--backend` to select an engine explicitly.

```sh
rtl-lab load examples/counter/counter.sv --backend verilator --top counter --tui
rtl-lab load examples/counter/counter.vhd --tui
rtl-lab load examples/counter/counter.vhd --backend nvc --top counter --tui
```

If static port discovery fails, unknown directions are intentionally not writable. Supply explicit port metadata to continue the initial experiment:

```sh
rtl-lab load examples/counter/counter.sv --tui \
    --direction clk=input --direction rst=input \
    --direction en=input --direction count=output --direction overflow=output
```

Without `--tui`, use the standard prompt-toolkit REPL. Both have normal editable input, history, completion and paste support. The TUI shows a live waveform pane and a separate scrollable log. Commands execute in a worker thread, and the simulator itself runs in a separate process.

At the prompt:

```text
signals
set rst 1
set en 0
periodic clk 5
run 10
set rst 0
set en 1
run 40
get count
watch clk rst en count next_count
view
```

The counter should be `0100` at tick 50 (four enabled rising edges). `next_count` is viewable if the simulator exposes it; if the backend hides it, leave it out of the watch list or inspect `signals` first.

## Multi-file designs

Pass source files in build order and select the top-level module or entity with `--top`. Use `--root .` when the sources are in sibling folders. Include and asset paths are relative to the project root.

```sh
rtl-lab load examples/tick_tock/tick_tock_clock.sv \
  examples/tick_tock/tick_tock_counter.sv \
  examples/tick_tock/tick_tock_overflows.sv \
  examples/tick_tock/tick_tock.sv --top tick_tock --tui
```

See the [Counter example](../examples/counter/README.md) for the external clock setup and rollover warmup. See the [Tick Tock example](../examples/tick_tock/README.md) for the VHDL source list and expected results.

## Startup scripts and batch mode

Use `--script FILE` with `load` or `restore` to run one RTL Lab command per line before opening the interactive prompt. Add `--tui` to open the full-screen UI at the resulting tick, with the script's commands and results in the log pane.

```sh
rtl-lab load examples/counter/counter.sv --script warmup.commands --tui
rtl-lab restore counter.rtlrun --script warmup.commands --tui
```

For example, a `warmup.commands` file could reset the counter, start its clock, and advance to tick 50:

```text
set rst 1
set en 0
periodic clk 5
run 10
set rst 0
set en 1
watch clk rst en count overflow
run until 50
```

A pause trigger stops the startup script and opens the UI at the hit. Remaining script lines are skipped. Use `continue` to resume the paused simulation run. Include `quit` in the script to exit immediately, optionally after `save FILE.rtlrun`. Use `--batch` to exit at the end of a script even if it has no `quit`.

```sh
rtl-lab load examples/counter/counter.sv --script examples/counter/warmup.commands --batch
```

## Find command help

Run `rtl-lab --help`, `rtl-lab load --help`, or `rtl-lab restore --help` from the shell. At the RTL Lab prompt, enter `help` for the command list or `help COMMAND` for syntax and examples.

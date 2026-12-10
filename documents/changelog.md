# Changelog

[Main README](../README.md) · [CLI Guide](cli.md) · [Python API](python.md) · [Simulation Workflows](simulation.md) · [Waveforms and Hierarchy](waveforms.md) · [Architecture and Validation](architecture.md) · **Changelog** · [Counter Example](../examples/counter/README.md) · [Tick Tock Example](../examples/tick_tock/README.md)

## 0.1.6

- **Top-level waveform view.** `watch visible` toggles a view of all available top-level ports, hiding internal signals and child-instance ports. `watch visible off` restores the previous watch list. Run bundles preserve the view setting.

## 0.1.5

- **Bounded runs.** `run until` waits for a checkpoint or edge watch with a default 5,000-tick budget.
- **Scheduled stimulus.** `set event` schedules temporary input overrides or periodic drives at specific ticks.
- **Replayable random stimulus.** Scheduled set events accept `RANDOM`, `RANDOM_VALUES`, and `RANDOM_RANGES` for single-bit inputs and buses. Choices can use duplicates or explicit weights, and the project seed reproduces draws on replay and restore.
- **Startup scripts.** `load --script FILE` and `restore --script FILE` run commands before opening the REPL or TUI. Use `--batch` or end the script with `quit` when it should exit.
- **Command help and expanded log.** `help COMMAND` shows syntax and examples. F12 or `maximize` expands or restores the TUI command and log area.

## 0.1.4

- **Reversible navigation.** Undo and redo can reverse a `goto`, `seek`, or `back`, including moves into the middle of a recorded run.
- **Automatic branch archives.** Changing a run from an earlier point preserves the previous run as a timestamped `.rtlrun` under `branches/`. The archive includes source files, launch arguments, the command history, and the fork point. The current run logs the archive path, and `# comment` adds a timestamped note.
- **Live hierarchy and waveform.** F11 opens foldable module boxes with source filenames, directional connections, and current pin values. The waveform appears alongside the hierarchy at 120 columns or wider.
- **Multi-file examples.** [Tick Tock](../examples/tick_tock/README.md) demonstrates a clock, an 8-bit counter, and an overflow counter in both SystemVerilog and VHDL.

## 0.1.3

- **Tick ruler on by default.** New views show the ruler and grid. Press F10 or enter `ruler off` to hide them. Saved ruler settings still apply when opening a run bundle.
- **Right-aligned waveform values.** The CURRENT column aligns values of different widths. Inside the waveform, values that change on the same tick align with the widest label when they fit.
- **NVC support for VHDL.** VHDL loads prefer GHDL when available and fall back to NVC. Use `--backend nvc` to select it explicitly. NVC supports automatic port direction discovery and native FST export.

## 0.1.2

- **Signal actions in the TUI.** Press Enter on a waveform signal row to inspect its current value. For writable signals, the menu also lets you stage a value, enter raw bits for logic signals, start periodic drive, or cancel a drive or pending write.
- **Time ruler and grid.** F10 toggles a tick ruler that follows panning and zoom. Major and minor markers can be configured or hidden independently. Ruler settings are saved in run bundles.
- **Replayable edge triggers.** Rising and falling edges on single-bit signals can add `^` marks to named event rows or pause a run at the matching tick. The TUI popup reports the hit, and the event menu lets you inspect, clear, or resume it. Clearing the triggered status preserves the marks and event history. Trigger state and events are reconstructed during replay and restore.
- **SystemVerilog example.** Added `counter0.sv`, an enabled rising-edge counter. It now lives in the consolidated [Counter example](../examples/counter/README.md).

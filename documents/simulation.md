# Simulation workflows

[Main README](../README.md) · [CLI Guide](cli.md) · [Python API](python.md) · **Simulation Workflows** · [Waveforms and Hierarchy](waveforms.md) · [Architecture and Validation](architecture.md) · [Changelog](changelog.md) · [Counter Example](../examples/counter/README.md) · [Tick Tock Example](../examples/tick_tock/README.md)

Control simulation time, schedule input changes, and save runs you can replay later.

## Time and input writes

- One tick defaults to 1 ns (`--tick-ps 1000`); set `--tick-ps 1` for picosecond resolution. The chosen tick must be representable by the simulator's resolution.
- `set` stages a write for the *next* tick. This makes multiple writes before one `run` simultaneous and permits consistent handling of read-only simulation phases.
- `run 1` advances one tick, applies scheduled writes, and reads settled values after HDL delta cycles.
- `periodic clk 5` drives low at the next tick, then alternates every five ticks; the full period is ten ticks. A manual `set` on the same signal cancels its oscillator.
- `stop clk` cancels periodic transitions and any pending write, leaving the current driven value unchanged.
- This is not wall-clock time. The worker waits for commands without advancing the simulation.

## Time travel and replay

```text
history              # zero-based command indices and active cursor
undo                 # undo the most recent navigation, or go back one journal command
redo                 # redo the navigation, or go forward one journal command
back 7               # rewind seven ticks, even inside a prior run
seek 6 7             # six whole commands, then seven ticks of command 6
seek 6               # exact boundary after six commands
goto 30              # latest command boundary/partial run at tick 30
replay               # rerun current prefix and compare the complete sampled trace
rebuild              # reread source files and replay; report whether trace matches
```

The controller starts a fresh simulation and replays the exact active command prefix. A cursor `(index, offset)` can point into a `run` command. After `goto`, `seek`, or `back`, `undo` returns to the earlier cursor position, even if it was inside a run. `redo` can reapply that navigation. Without pending navigation, `undo` and `redo` step by journal command. This includes zero-time changes to staged stimulus. Time-based seek selects the latest applicable zero-time commands at the requested tick.

When you issue a state-changing command at an earlier cursor, RTL Lab saves the previous run through the end of its journal before applying the change. The CLI writes a timestamped `.rtlrun` under `branches/` in the directory where it was launched. The archive includes the original source snapshot, waveform, command-line arguments, timestamps, comments, and fork position. The new run prints a comment with the archive path. Enter `# your note` to add your own timestamped comment, or use `logs` to see the notes again. Open an archived branch with `rtl-lab restore branches/<file>.rtlrun --tui`.

Successful replay restores registers, pending HDL events, staged writes and clock phase through re-execution. A failed rebuild leaves the prior live simulator untouched. An interrupted native command invalidates that worker; `replay` reconstructs the last committed state. Each restart currently rebuilds the native model; a content-addressed compile cache is a later optimization.

## Edge triggers

In the TUI, open a single-bit signal's Enter menu and choose **Add or update edge trigger**. Enter an edge, an action, and an optional name for the event row. The signal name is the default.

```text
trigger add clk both log clock_edges
trigger add en rise pause enable_break
trigger status
trigger history clock_edges
```

- `rise` matches a sampled low-to-high transition. `fall` matches high-to-low. `both` matches either. Unknown and high-impedance states do not count as either level.
- Each hit places a `^` on the named event row at the matching tick. These rows are separate from HDL signals. `pause` also stops the run on that tick and opens a TUI popup. Enter or Esc dismisses the popup.
- Press Enter on an event row to see its status, read its event history, clear it, or continue a paused run. `trigger clear NAME` clears the status and keeps the marks. `continue` runs the remaining ticks and can pause again.
- A fresh `run N` clears triggered statuses and replaces the previous run's remaining ticks. Clearing a status keeps the prior events. `trigger remove NAME` disarms the trigger and preserves its recorded events.
- Trigger setup and clearing are journaled. Seeking, replaying, and restoring a bundle reconstruct the events and pause state at the active cursor. Trigger events are also included in JSON trace exports.

## Run until a checkpoint or watch

```text
run until 1320
run until 1320 runout 1000
trigger add overflow rise log rollover
run until watch rollover
run until watch
runout 8000
```

A checkpoint is an absolute simulation tick. A watch is an edge trigger configured with `trigger add`. `run until watch NAME` stops on the next hit for that watch, including watches configured to log. Omit the name to wait for any configured trigger. The default runout is **5000 ticks from the current cursor**. Set it with `runout N` or override it for one command with `runout N` at the end of that command. A different pause trigger can interrupt the run first. Use `continue` to resume the same target with the remaining tick budget.

## Schedule input events

```text
set event at 1320 set rst_n 0 for 5
set event from 1320 to 1324 set rst_n 0
set event at 1400 periodic en_n 2 1 0 for 10
set event from 1400 to 1409 periodic en_n 2 1 0
```

Schedule events on future ticks and known writable inputs. The two reset commands above are equivalent forms, with tick 1324 included. Scheduled periodic drives start at the supplied high value, switch to the low value after `HALF` ticks, and continue alternating. The two periodic examples are also equivalent.

A finite event temporarily overrides the input. On the tick after the event ends, the underlying drive resumes, including the phase of any ordinary periodic drive. When finite events overlap on one input, the most recently scheduled active event takes precedence. An `at` periodic event without `for` starts an ongoing drive at that tick. An ordinary `set`, `periodic`, or `stop` can replace it after it starts.

Scheduled events and the actual ticks advanced by bounded runs are journaled, so replay, time travel, and run bundle restore reproduce them.

### Random values for scheduled events

Put a random value source where the `VALUE` would go in a scheduled `set`:

```text
set event at 100 set en RANDOM 0 1 for 50
set event at 100 set en RANDOM 0 1 X Z U for 50
set event at 100 set en RANDOM 0 0 0 1 1 for 50
set event from 100 to 149 set en RANDOM 0:30 1:70
set event at 100 set data RANDOM_VALUES 456 1241 9 33 for 50
set event from 100 to 149 set data RANDOM_RANGES 120 990
```

Every tick in the event gets an independent draw. Repeating a value increases its odds, so the third example has a 3:2 bias toward zero. Explicit weights must all be nonnegative, sum to at most 100, and include a positive weight. A total below 100 is scaled proportionally. The weights are probabilities, so a short run can differ from the expected split.

`RANDOM_VALUES` chooses from the listed integers. `RANDOM_RANGES` draws uniformly between the two inclusive bounds. Integer values must fit the destination width. A single logic-state token such as `Z` fills every bit of a bus. The observed states depend on the simulator. For example, NVC preserves VHDL `U`, while Icarus displays it as `X`.

Set the project seed with `rtl-lab load SOURCE --seed N` to choose a different sequence. Replay and bundle restore regenerate the same draws, including after a bounded run or seek. Enter `help random` for syntax and examples.

## Portable run bundles

```text
save session.rtlrun
```

The file is a ZIP with a JSON manifest and source bytes, not a pickled Python object or a native memory dump:

```text
session.rtlrun
├── run.json
└── sources/
    └── counter.sv
```

`run.json` includes format version, backend and top, ordered sources, hashes, build/test arguments, generics/parameters, include paths, defined macros, seed, plusargs, tick resolution, explicitly captured environment, relevant host tool environment, tool versions, command journal, active cursor, audit log, sparse sampled trace, signal metadata and view settings. The CLI audit includes raw commands; the replay journal only includes state-changing commands. Declared assets and common HDL include headers are bundled, but no arbitrary project tree is copied by default. The recorded seed is passed to Cocotb; simulator-specific random seeds should additionally be configured with the engine's own options where applicable. Saved tool/environment provenance is compared on restore. Full environment and secret values are not harvested; explicitly supplied `--env` values are stored in clear text in the bundle, so do not include secrets.

Inspect or export a saved trace *without any HDL simulator*:

```sh
rtl-lab view session.rtlrun --signals clk count
rtl-lab export session.rtlrun slice.csv --start 10 --end 40 --signals clk count
```

Resume simulation:

```sh
rtl-lab restore session.rtlrun --tui
```

The default restore validates hashes and compares the replayed trace with the saved trace. `--allow-divergence` permits a replay that differs, e.g. due to a different simulator version. Portability means replayable input plus inspectable output, not identical execution across different engines, OSes or external side effects. Arbitrary file I/O, foreign interfaces, host clocks, external stimulus and simulator-specific uninitialized-state behavior can make a run nondeterministic. Use trusted HDL and archives: restoring an archive compiles and executes its design and options. Native process isolation is a stability boundary, not an OS sandbox.

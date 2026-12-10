# RTL Lab 0.1.6

A Python-first interactive HDL laboratory: **one library, a command shell, and a terminal waveform workbench.** No custom HDL interpreter, generated DPI wrappers, C++ bindings, or line editor.

![RTL Lab terminal showing Tick Tock waveforms, the tick ruler, and the command log](screenshots/rtl-lab_screenshot_001.png)

**Status:** Early-stage workbench for learning RTL and debugging small designs. Try Icarus first on macOS.

## What's new in 0.1.6

- **Top-level waveform view.** `watch visible` toggles a view of all available top-level ports, hiding internal signals and child-instance ports. `watch visible off` restores the previous watch list. Run bundles preserve the view setting.

## What's new in 0.1.5

- **Bounded runs.** `run until` waits for a checkpoint or edge watch with a default 5,000-tick budget.
- **Scheduled stimulus.** `set event` schedules temporary input overrides or periodic drives at specific ticks.
- **Replayable random stimulus.** Scheduled set events accept `RANDOM`, `RANDOM_VALUES`, and `RANDOM_RANGES` for single-bit inputs and buses. Choices can use duplicates or explicit weights, and the project seed reproduces draws on replay and restore.
- **Startup scripts.** `load --script FILE` and `restore --script FILE` run commands before opening the REPL or TUI. Use `--batch` or end the script with `quit` when it should exit.
- **Command help and expanded log.** `help COMMAND` shows syntax and examples. F12 or `maximize` expands or restores the TUI command and log area.

## What's new in 0.1.4

- **Reversible navigation.** Undo and redo can reverse a `goto`, `seek`, or `back`, including moves into the middle of a recorded run.
- **Automatic branch archives.** Changing a run from an earlier point preserves the previous run as a timestamped `.rtlrun` under `branches/`. The archive includes source files, launch arguments, the command history, and the fork point. The current run logs the archive path, and `# comment` adds a timestamped note.
- **Live hierarchy and waveform.** F11 opens foldable module boxes with source filenames, directional connections, and current pin values. The waveform appears alongside the hierarchy at 120 columns or wider.
- **Multi-file examples.** [Tick Tock](examples/tick_tock/README.md) demonstrates a clock, an 8-bit counter, and an overflow counter in both SystemVerilog and VHDL.

## What's new in 0.1.3

- **Tick ruler on by default.** New views show the ruler and grid. Press F10 or enter `ruler off` to hide them. Saved ruler settings still apply when opening a run bundle.
- **Right-aligned waveform values.** The CURRENT column aligns values of different widths. Inside the waveform, values that change on the same tick align with the widest label when they fit.
- **NVC support for VHDL.** VHDL loads prefer GHDL when available and fall back to NVC. Use `--backend nvc` to select it explicitly. NVC supports automatic port direction discovery and native FST export.

## What's new in 0.1.2

- **Signal actions in the TUI.** Press Enter on a waveform signal row to inspect its current value. For writable signals, the menu also lets you stage a value, enter raw bits for logic signals, start periodic drive, or cancel a drive or pending write.
- **Time ruler and grid.** F10 toggles a tick ruler that follows panning and zoom. Major and minor markers can be configured or hidden independently. Ruler settings are saved in run bundles.
- **Replayable edge triggers.** Rising and falling edges on single-bit signals can add `^` marks to named event rows or pause a run at the matching tick. The TUI popup reports the hit, and the event menu lets you inspect, clear, or resume it. Clearing the triggered status preserves the marks and event history. Trigger state and events are reconstructed during replay and restore.
- **SystemVerilog example.** Added [`counter0.sv`](examples/counter0.sv), a counter that updates on each rising clock edge when enabled.

## 1. Install on macOS

```sh
brew install icarus-verilog verilator nvc
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[sv,test]'
```

Only the chosen simulator needs to be installed. Verilator also requires its native build toolchain. The `sv` extra installs the PySlang parser for SystemVerilog port directions and static declarations. Cocotb 2.0.x is pinned because its runner interface is experimental. Python >= 3.10; this implementation targets macOS/Linux.

## 2. First run

```sh
rtl-lab load examples/counter.sv --tui
```

By default, `.sv` and `.v` use Icarus. VHDL files (`.vhd` and `.vhdl`) use GHDL if it is on `PATH`, then fall back to NVC. The top module or entity defaults to the first source's filename stem. Use `--backend` to select an engine explicitly.

```sh
rtl-lab load examples/counter.sv --backend verilator --top counter --tui
rtl-lab load examples/counter.vhd --tui
rtl-lab load examples/counter.vhd --backend nvc --top counter --tui
```

If static port discovery fails, unknown directions are intentionally not writable. Supply explicit port metadata to continue the initial experiment:

```sh
rtl-lab load examples/counter.sv --tui \
    --direction clk=input --direction rst=input \
    --direction en=input --direction count=output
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

### Time semantics (important)

- One tick defaults to 1 ns (`--tick-ps 1000`); set `--tick-ps 1` for picosecond resolution. The chosen tick must be representable by the simulator's resolution.
- `set` stages a write for the *next* tick. This makes multiple writes before one `run` simultaneous and permits consistent handling of read-only simulation phases.
- `run 1` advances one tick, applies scheduled writes, and reads settled values after HDL delta cycles.
- `periodic clk 5` drives low at the next tick, then alternates every five ticks; the full period is ten ticks. A manual `set` on the same signal cancels its oscillator.
- `stop clk` cancels periodic transitions and any pending write, leaving the current driven value unchanged.
- This is not wall-clock time. The worker waits for commands without advancing the simulation.

## 3. Time travel and replay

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

## 4. Visualization and exporting

```text
watch all
watch ports
watch visible
watch clk count
speed 1
speed 2
speed 4
speed 8
scroll left 4
scroll right
zoom out
zoom in
height 3
height clk 5
height clk default
format hex
format count signed
format count default
colors off
colors on
tail
select 10 40
export counter-slice.csv
export counter-slice.json 10 40 clk count
export counter-slice.vcd 10 40 clk count
```

`watch visible` toggles a view of all available top-level inputs, outputs, and inouts. In the Tick Tock example, use these commands to switch between a single signal and the top-level ports:

```text
watch q
watch visible on
watch visible off
```

With the view on, the waveform shows `q`, `q_n`, `rst_n`, `en_n`, `count`, `overflow`, and `overflow_count`. Turning it off restores the previous selection of just `q`. Use `watch all` to return to the default waveform selection.

TUI keys: F2/F3 pan, F4/F5 zoom, F6 cycle scroll speed, F7 follow, F8 help, F9 toggle colors, F10 toggle ruler, F11 design hierarchy, F12 expand or restore the log, Ctrl-W focus panes, Ctrl-Q quit.

### Reading help in the TUI

Press **F8** for the command list, or enter `help COMMAND` for syntax and examples. Try `help run until`, `help set event`, `help random`, or `help script`. Press **F12** or enter `maximize` to expand the command and log area. Press F12 again to restore the waveform or hierarchy. Use **Ctrl-W** to focus the log, then use the arrow keys or Page Up and Page Down to read long output.

### Design hierarchy

Enter `hierarchy` or press **F11** in the TUI to show or hide the hierarchy. At 120 columns or wider, the waveform stays visible on the right. Use Ctrl-W to move between panes. On narrower terminals, the hierarchy uses the full width. With the hierarchy pane focused, place the cursor on a module and press **Enter** to fold or unfold it. The command equivalent is `hierarchy fold u_clock`, with `.` selecting the top. Use `hierarchy internals` to show or hide internal signals beneath each box.

Inputs appear on the left and outputs on the right, with current values at the active simulation cursor. Buses show binary by default and follow the same `format` settings as the waveform. The connection list shows the direction of direct nets between named ports. The view marks the `_n` active-low naming convention with a bubble and shows simple inverters and explicit SystemVerilog pull primitives when compiler metadata identifies them. Direct connection details come from PySlang for SystemVerilog and from NVC for supported VHDL entity port maps. For other cases the view shows the hierarchy and ports available from the simulator.

### Waveform display settings

- `height N` changes the default row height (1–8 text lines). `height SIGNAL N` overrides an individual signal; `height SIGNAL default` clears that override. Height 1 retains the compact waveform; larger heights give scalar high/low levels distinct vertical positions. Buses use a value line plus a top rail at height 2 and both top and bottom rails at height 3 or greater.
- `format bin|hex|dec|signed|oct` sets the default bus format. `format SIGNAL FORMAT` overrides one signal; `format SIGNAL default` clears its override. `dec` is unsigned, `signed` is two's-complement decimal using the signal width. Binary is the default. Non-binary logic values such as `10XZ` remain raw rather than being converted to incorrect numbers.
- `colors on|off|toggle` (or F9) switches the display between colored and unstyled terminal text. Single-bit high/1/H is green, low/0/L red, high-Z blue, and unknown yellow. Multi-bit and integer waveform labels and current values are white, including raw mixed-state vectors. Actual shades depend on the terminal palette. Transitions hidden within a zoomed-out scalar column use a neutral color.
- The tick ruler is on by default. F10 (or `ruler toggle`) shows or hides it. Its labels adapt to zoom and panning. The major and minor grid lines shade the waveform columns that contain their ticks, including when several ticks share a column. At higher magnification the grid marks the first column of each matching tick.
- Use `grid major 20` or `grid minor 5` to set an interval in ticks. Each interval is anchored at tick zero. Both default to `auto`, which adapts to the scale. Use `grid major off` or `grid minor off` to hide either set of markers. The tick ruler remains visible with both grids off. F9 removes the background colors while keeping the ruler readable.
- The right-hand `CURRENT` column right-aligns the latest recorded values, even while viewing earlier history. Historical bus values that start at the same tick align with the right edge of the widest label when they fit at that position. Other values are centered in their stable intervals. Taller rows show an ellipsis for intervals too narrow to label. `zoom in` can now expand individual ticks to 2, 4, 8, ... 256 columns/tick; zooming out reverses the scale. This does not resample or modify the trace. Use a shorter number format for wide vectors when necessary.
- A horizontal divider separates the legend and headings from the waveforms. The read-only waveform buffer contains plain text, with colors applied through prompt-toolkit's lexer. Standard text copying does not include escape sequences. The viewport adapts to terminal width changes, and very wide values remain accessible by horizontal scrolling.

In the TUI, use Ctrl-W or Shift-Tab to focus the waveform pane. Move the cursor to any line of a signal's row and press Enter. Use Up/Down to choose an action, Enter to confirm, or Esc to close the menu. All signals offer a current-value readout. Writable signals also offer a staged value, raw bits for logic signals, periodic drive, and cancellation of a periodic drive or staged write. For periodic drive, enter a half-period in ticks and optionally both low and high values.

Display settings, signal overrides and the watch list are stored by the `save` command and restored from `.rtlrun` archives. Earlier archives use defaults for new fields. Global changes do not erase per-signal overrides. All settings are view-only; they never change the RTL, stimulus journal, or exported raw values.

Example Python use:

```python
from rtl_lab import Viewport

v = Viewport(row_height=3, bus_format='hex', colors=True)
v.set_height(5, 'clk')
v.set_format('signed', 'count')
print(v.render(sim.trace))  # plain text, backwards-compatible API
# v.render_lines(sim.trace) returns styled (style, text) fragments.
```

Offline viewing uses saved preferences, with optional global overrides:

```sh
rtl-lab view counter.rtlrun --height 3 --format hex --magnify 4 --colors on
rtl-lab view counter.rtlrun --start 0 --zoom 2 --colors off
```

The waveform uses `_`/`‾` for compact low/high, `│` for transitions (including transitions within zoomed-out columns), `x`/`z` for unknown/high impedance, `=` for stable compact buses, and `·` for missing samples. Use `get` or CSV/JSON exports for exact sampled bus values. Redirected CLI output remains plain text.

A selected slice includes the value at its start and all sampled transitions up to and including its end. CSV retains original ticks and time in ps; JSON records the origin tick and rebased samples; VCD rebases the selected interval to 0 ps and preserves hierarchy where possible. VCD supports four logic states only, so VHDL nine-state values are mapped to four states for VCD; CSV/JSON preserve the original strings. The interactive trace samples settled values at every tick, not every simulator delta cycle. Sub-tick changes can be lost from the interactive trace.

For a full native waveform, replay the active journal prefix in a separate tracing-enabled worker, finalize it, and copy out the simulator's own file:

```text
native full.fst       # Icarus or NVC
native full.vcd       # Verilator
native full.ghw       # GHDL
```

Native output and exposure depend on simulator capabilities. The native export is not a native checkpoint or the source of the interactive trace. The native integration tests cover waveform export.

### Edge triggers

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

### Run until a checkpoint or watch

```text
run until 1320
run until 1320 runout 1000
trigger add overflow rise log rollover
run until watch rollover
run until watch
runout 8000
```

A checkpoint is an absolute simulation tick. A watch is an edge trigger configured with `trigger add`. `run until watch NAME` stops on the next hit for that watch, including watches configured to log. Omit the name to wait for any configured trigger. The default runout is **5000 ticks from the current cursor**. Set it with `runout N` or override it for one command with `runout N` at the end of that command. A different pause trigger can interrupt the run first. Use `continue` to resume the same target with the remaining tick budget.

### Schedule input events

```text
set event at 1320 set rst_n 0 for 5
set event from 1320 to 1324 set rst_n 0
set event at 1400 periodic en_n 2 1 0 for 10
set event from 1400 to 1409 periodic en_n 2 1 0
```

Schedule events on future ticks and known writable inputs. The two reset commands above are equivalent forms, with tick 1324 included. Scheduled periodic drives start at the supplied high value, switch to the low value after `HALF` ticks, and continue alternating. The two periodic examples are also equivalent.

A finite event temporarily overrides the input. On the tick after the event ends, the underlying drive resumes, including the phase of any ordinary periodic drive. When finite events overlap on one input, the most recently scheduled active event takes precedence. An `at` periodic event without `for` starts an ongoing drive at that tick. An ordinary `set`, `periodic`, or `stop` can replace it after it starts.

Scheduled events and the actual ticks advanced by bounded runs are journaled, so replay, time travel, and run bundle restore reproduce them.

#### Random values for scheduled events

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

## 5. Portable run bundles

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

## 6. Import as a module

```python
from rtl_lab import Session, Cursor

with Session.load('examples/counter.sv', backend='icarus') as sim:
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

Multi-file designs (sources in build order; includes and assets relative to root):

```python
with Session.load(['rtl/pkg.sv', 'rtl/top.sv'], root='.', top='top',
                  includes=['rtl/include'], assets=['rom.hex'],
                  defines={'FEATURE': 1}, parameters={'WIDTH': 8}) as sim:
    print(sim.signals)
```

The initial bundle captures these source bytes. Rebuild from edited original files with `sim.rebuild()`; after restoring a bundle, explicitly provide the source root when rebuilding against edited disk files.

### Startup scripts and batch mode

Use `--script FILE` with `load` or `restore` to run one RTL Lab command per line before opening the interactive prompt. Add `--tui` to open the full-screen UI at the resulting tick, with the script's commands and results in the log pane.

```sh
rtl-lab load examples/counter.sv --script warmup.commands --tui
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
watch clk rst en count
run until 50
```

A pause trigger stops the startup script and opens the UI at the hit. Remaining script lines are skipped. Use `continue` to resume the paused simulation run. Include `quit` in the script to exit immediately, optionally after `save FILE.rtlrun`. Use `--batch` to exit at the end of a script even if it has no `quit`.

```sh
rtl-lab load examples/counter.sv --script examples/counter.commands --batch
```

## 7. Internal layout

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

The simulator compiles the HDL and performs every hardware operation. Metadata from PySlang, GHDL, or NVC annotates live handles and known missing declarations. There is no separate HDL lexer, simulator, VCD parser, unsafe FFI or custom command editor here. Runtime probes are observation filters on already exposed handles; changing the watch list does not restart the engine. Internal HDL variables/arrays/generate constructs can be unavailable due to optimization or simulator limitations. The initial implementation enumerates scalar logic, packed logic arrays, and integer handles; it is not a complete introspection or force/release engine. VHDL static metadata is currently top-level ports only. SV static metadata includes ordinary instance, variable and net declarations when the parser resolves them; not every declaration is represented.

## 8. Test and validation status

```sh
python -m pytest -q
python -m pytest -q tests/test_native.py
```

Core tests cover replay, navigation, branch archives, waveform display, triggers, startup scripts, and scheduled stimulus. The 0.1.6 suite passed 50 tests on macOS, including native tests with Icarus, Verilator, and NVC. The GHDL case was skipped because GHDL was unavailable. Native random-stimulus tests verify bus values and replay with Icarus and NVC.

The deliberately conservative initial implementation samples every signal every tick. This is appropriate for educational designs but not optimized for large designs or millisecond runs at picosecond precision. Undo currently restarts and recompiles rather than using simulator-specific native checkpoints. Native backends, parser coverage, TUI focus behavior, and raw trace output must be exercised on the target host before calling this production ready.

References: [Cocotb 2.0.1 runner](https://docs.cocotb.org/en/v2.0.1/runner.html), [Cocotb handle API](https://docs.cocotb.org/en/v2.0.1/library_reference.html), [Slang](https://sv-lang.com/user-manual.html), [GHDL command reference](https://ghdl.github.io/ghdl/using/CommandReference.html), [NVC](https://www.nickg.me.uk/nvc/), [prompt-toolkit](https://python-prompt-toolkit.readthedocs.io/).

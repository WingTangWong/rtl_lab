# Waveforms and hierarchy

[Main README](../README.md) · [CLI Guide](cli.md) · [Python API](python.md) · [Simulation Workflows](simulation.md) · **Waveforms and Hierarchy** · [Architecture and Validation](architecture.md) · [Changelog](changelog.md) · [Counter Example](../examples/counter/README.md) · [Tick Tock Example](../examples/tick_tock/README.md)

Choose signals to display, inspect the design hierarchy, and export waveform data.

## Waveform commands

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

## Reading help in the TUI

Press **F8** for the command list, or enter `help COMMAND` for syntax and examples. Try `help run until`, `help set event`, `help random`, or `help script`. Press **F12** or enter `maximize` to expand the command and log area. Press F12 again to restore the waveform or hierarchy. Use **Ctrl-W** to focus the log, then use the arrow keys or Page Up and Page Down to read long output.

## Design hierarchy

Enter `hierarchy` or press **F11** in the TUI to show or hide the hierarchy. At 120 columns or wider, the waveform stays visible on the right. Use Ctrl-W to move between panes. On narrower terminals, the hierarchy uses the full width. With the hierarchy pane focused, place the cursor on a module and press **Enter** to fold or unfold it. The command equivalent is `hierarchy fold u_clock`, with `.` selecting the top. Use `hierarchy internals` to show or hide internal signals beneath each box.

Inputs appear on the left and outputs on the right, with current values at the active simulation cursor. Buses show binary by default and follow the same `format` settings as the waveform. The connection list shows the direction of direct nets between named ports. The view marks the `_n` active-low naming convention with a bubble and shows simple inverters and explicit SystemVerilog pull primitives when compiler metadata identifies them. Direct connection details come from PySlang for SystemVerilog and from NVC for supported VHDL entity port maps. For other cases the view shows the hierarchy and ports available from the simulator.

## Waveform display settings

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

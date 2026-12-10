# RTL Lab 0.1.6

A Python-first interactive HDL laboratory: **one library, a command shell, and a terminal waveform workbench.** No custom HDL interpreter, generated DPI wrappers, C++ bindings, or line editor.

![RTL Lab terminal showing Tick Tock waveforms, the tick ruler, and the command log](screenshots/rtl-lab_screenshot_001.png)

**Status:** Early-stage workbench for learning RTL and debugging small designs. Try Icarus first on macOS.

## Dependencies

- Python 3.10 or newer on macOS or Linux.
- Cocotb 2.0.x and prompt-toolkit, installed by the Python package.
- An HDL simulator. Use Icarus Verilog or Verilator for Verilog and SystemVerilog, or GHDL or NVC for VHDL. Install only the engines you plan to use. Verilator also requires its native build toolchain.
- The optional `sv` extra installs PySlang for SystemVerilog port and hierarchy metadata. The `test` extra installs pytest.

## Install on macOS

From the repository root, install the simulator you need and set up the Python environment:

```sh
brew install icarus-verilog verilator nvc
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[sv,test]'
```

On Linux, install your simulator separately and run the same Python environment and install commands.

## Documentation

- [Command-line guide](documents/cli.md) — load single- and multi-file designs, use the REPL or TUI, and run startup scripts or batch jobs.
- [Python API](documents/python.md) — load, drive, inspect, and replay a design from Python 3.
- [Simulation workflows](documents/simulation.md) — navigate time, schedule stimulus, configure triggers, and save or restore run bundles.
- [Waveforms and hierarchy](documents/waveforms.md) — select signals, inspect modules, customize the TUI, and export traces.
- [Architecture and validation](documents/architecture.md) — understand the simulator worker and run the test suite.
- [Changelog](documents/changelog.md) — review what changed in each release.

## Examples

- [Counter example](examples/counter/README.md) — drive an external clock and observe a 4-bit counter wrap.
- [Tick Tock example](examples/tick_tock/README.md) — run a multi-file counter design in SystemVerilog or VHDL.
- [Flip-flops and latches](examples/flip_flops/README.md) — compare unclocked latches and clocked flip-flops.
- [Tri-state line buffers](examples/tri_state_line_buffers/README.md) — compare direct and latched values with output enable.
- [3-to-8 decoder and demultiplexer](examples/mux_3_in_8_out/README.md) — route a bit to one of eight outputs and hold the selection.
- [8-bit serial-in, parallel-out](examples/shift_in_parallel_out/README.md) — shift in a byte and hold a captured parallel output.
- [8-bit parallel-in, serial-out](examples/parallel_in_shift_out/README.md) — send a byte most significant bit first with an optional held output.

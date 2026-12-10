# 8-bit serial-in, parallel-out shift register

[Main README](../../README.md) · [CLI Guide](../../documents/cli.md) · [Python API](../../documents/python.md) · [Simulation Workflows](../../documents/simulation.md) · [Waveforms and Hierarchy](../../documents/waveforms.md) · [Architecture and Validation](../../documents/architecture.md) · [Changelog](../../documents/changelog.md) · [All Examples](../../README.md#examples)

On a rising edge of the external `clk`, the register shifts left when `shift_en=1`. The new `serial_in` bit enters bit 0. Send a byte most significant bit first to read it in the usual order on the parallel output.

- `parallel_out[7:0]` shows the shift register immediately after each shift.
- `latched_out[7:0]` holds a captured byte. A rising edge with `latch_en=1` copies the shift register value from just before the edge.

Use the direct output to see bits accumulate. Use the captured output to keep a completed byte stable while shifting the next one. To capture the completed byte, set `shift_en=0` and `latch_en=1` for an extra rising edge. Active-high synchronous `rst` clears both outputs on a rising edge.

## Run the warmup

From the repository root, load one implementation with the shared [warmup script](warmup.commands).

```sh
rtl-lab load examples/shift_in_parallel_out/shift_in_parallel_out.sv \
  --script examples/shift_in_parallel_out/warmup.commands --tui
rtl-lab load examples/shift_in_parallel_out/shift_in_parallel_out.vhd \
  --script examples/shift_in_parallel_out/warmup.commands --tui
```

The script shifts in `10100101` (0xA5), captures it, then shifts in one more 1. At tick 22, `parallel_out=01001011` while `latched_out=10100101`.

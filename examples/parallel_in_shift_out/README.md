# 8-bit parallel-in, serial-out shift register

[Main README](../../README.md) · [CLI Guide](../../documents/cli.md) · [Python API](../../documents/python.md) · [Simulation Workflows](../../documents/simulation.md) · [Waveforms and Hierarchy](../../documents/waveforms.md) · [Architecture and Validation](../../documents/architecture.md) · [Changelog](../../documents/changelog.md) · [All Examples](../../README.md#examples)

On a rising edge of the external `clk`, `load=1` loads `parallel_in[7:0]`. On later edges, `shift_en=1` shifts left and fills bit 0 with zero. Load takes precedence if both are high. Active-high synchronous `rst` clears the shift register and the output latch.

- `serial_out` shows the current most significant bit, including the first bit immediately after loading.
- `latched_out` samples `serial_out` from just before a rising edge when `latch_en=1`. Otherwise it holds.

To send a byte most significant bit first, load it, then assert `shift_en` and `latch_en` together for eight edges. On each edge, the output latch captures the outgoing bit while the direct output advances to the next one.

## Run the warmup

From the repository root, load one implementation with the shared [warmup script](warmup.commands).

```sh
rtl-lab load examples/parallel_in_shift_out/parallel_in_shift_out.sv \
  --script examples/parallel_in_shift_out/warmup.commands --tui
rtl-lab load examples/parallel_in_shift_out/parallel_in_shift_out.vhd \
  --script examples/parallel_in_shift_out/warmup.commands --tui
```

The script loads 0xA5, captures its first bit while shifting once, then keeps shifting with the output latch disabled. At tick 10, `serial_out=0` and `latched_out=1`.

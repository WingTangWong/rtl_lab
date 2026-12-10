# Counter with overflow

[Main README](../../README.md) · [CLI Guide](../../documents/cli.md) · [Python API](../../documents/python.md) · [Simulation Workflows](../../documents/simulation.md) · [Waveforms and Hierarchy](../../documents/waveforms.md) · [Architecture and Validation](../../documents/architecture.md) · [Changelog](../../documents/changelog.md) · **Counter Example** · [Tick Tock Example](../tick_tock/README.md)

The SystemVerilog and VHDL designs implement the same 4-bit counter. The counter samples its inputs on each rising edge of `clk`. There is no built-in clock, so drive `clk` manually or ask RTL Lab to drive it periodically.

| Signal | Role |
| --- | --- |
| `clk` | External clock input |
| `rst` | Active-high synchronous reset |
| `en` | Active-high count enable |
| `count` | 4-bit count from 0 to 15 |
| `overflow` | High from the enabled edge that wraps 15 to 0 until the next rising edge |

## Run the warmup

From the repository root, load one implementation with the shared [warmup script](warmup.commands).

```sh
rtl-lab load examples/counter/counter.sv --script examples/counter/warmup.commands --tui
rtl-lab load examples/counter/counter.vhd --script examples/counter/warmup.commands --tui
```

The script holds reset high and enable low for the first rising edge, using `periodic clk 5` to drive a clock with a 5-tick half-period. At tick 10 it stages reset low and enable high, which take effect on tick 11. It then runs to tick 166, the 16th enabled rising edge. The TUI opens with `count = 0000` and `overflow = 1`. Enter `run 10` to see `count = 0001` and `overflow = 0`.

To set it up yourself, omit `--script` and enter the commands from [warmup.commands](warmup.commands) at the RTL Lab prompt.

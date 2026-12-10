# Tick Tock

[Main README](../../README.md) · [CLI Guide](../../documents/cli.md) · [Python API](../../documents/python.md) · [Simulation Workflows](../../documents/simulation.md) · [Waveforms and Hierarchy](../../documents/waveforms.md) · [Architecture and Validation](../../documents/architecture.md) · [Changelog](../../documents/changelog.md) · [Counter Example](../counter/README.md) · **Tick Tock Example**

This example has the same four modules in VHDL and SystemVerilog. Load one set of source files at a time.

| File stem | Role |
| --- | --- |
| `tick_tock` | Wires shared active-low `rst_n` and `en_n` to all three instances. |
| `tick_tock_clock` | Toggles `q` and its complement `q_n` every 10 ns while enabled. |
| `tick_tock_counter` | Advances an 8-bit counter on each rising edge of `q`. It raises `overflow` when the count wraps from 255 to 0. |
| `tick_tock_overflows` | Advances a second 8-bit counter on each rising edge of `overflow`. |

Pull `rst_n` low to reset the clock and both counters. Pull `en_n` low to enable them. When disabled, the clock holds its phase and the counters hold their values. The clock uses simulation delays. At RTL Lab's default resolution of 1 ns per tick, each half-period is 10 ticks.

## Load the design

Run one of these commands from the repository root.

**SystemVerilog**

```sh
rtl-lab load examples/tick_tock/tick_tock_clock.sv \
  examples/tick_tock/tick_tock_counter.sv \
  examples/tick_tock/tick_tock_overflows.sv \
  examples/tick_tock/tick_tock.sv --top tick_tock --tui
```

**VHDL**

```sh
rtl-lab load examples/tick_tock/tick_tock_clock.vhd \
  examples/tick_tock/tick_tock_counter.vhd \
  examples/tick_tock/tick_tock_overflows.vhd \
  examples/tick_tock/tick_tock.vhd --top tick_tock --tui
```

## Run the warmup

Add `--script examples/tick_tock/warmup.commands` to either load command above. The [warmup script](warmup.commands) asserts reset with the clock disabled, then releases reset and enables the clock. It runs for 100 more ticks, about five clock periods at the default resolution. The TUI opens at tick 101 with `count = 00000101` and `overflow_count = 00000000`.

## Check rollover

Start a fresh run without the warmup script. At the RTL Lab prompt, reset the design, release reset, and run to the tick before the first rollover.

```text
watch q q_n count overflow overflow_count
set rst_n 0
set en_n 0
run 1
set rst_n 1
run 5110
get count
get overflow_count
```

At tick 5111, `count` is `11111111` and `overflow_count` is `00000000`. Run one more tick to see the first rollover.

```text
run 1
get count
get overflow
get overflow_count
```

At tick 5112, `count` is `00000000`, `overflow` is `1`, and `overflow_count` is `00000001`. Run another `5120` ticks to see `overflow_count` reach `00000010`. Use `signals` to inspect the child instances `u_clock`, `u_counter`, and `u_overflows`.

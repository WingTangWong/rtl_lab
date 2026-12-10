# Flip-flops and latches

[Main README](../../README.md) · [CLI Guide](../../documents/cli.md) · [Python API](../../documents/python.md) · [Simulation Workflows](../../documents/simulation.md) · [Waveforms and Hierarchy](../../documents/waveforms.md) · [Architecture and Validation](../../documents/architecture.md) · [Changelog](../../documents/changelog.md) · [All Examples](../../README.md#examples)

Compare six ways to store one bit. Each model exposes a `q_*` output and a complementary `q_*_n` output, the equivalent of Q and Q′. The `_n` output is the inverse for known binary states.

| Model | Inputs | When Q changes |
| --- | --- | --- |
| SR latch (`q_sr`) | `s`, `r` | Set with `s=1`, reset with `r=1`, and hold with both low. Both high is forbidden and modeled as unknown. There is no clock. |
| D latch (`q_dl`) | `d`, `gate` | Follows D while `gate=1` and holds the last value while `gate=0`. There is no clock or separate reset. |
| D flip-flop (`q_d`) | `d`, `clk`, `rst` | Samples D on the rising edge. Active-high synchronous reset clears Q on that edge. |
| D flip-flop with asynchronous reset (`q_da`) | `d`, `clk`, `rst` | Samples D on the rising edge. Active-high reset clears Q as soon as it is asserted. |
| JK flip-flop (`q_jk`) | `j`, `k`, `clk`, `rst` | On each rising edge, JK = 00 holds, 01 clears, 10 sets, and 11 toggles Q. Active-high reset is asynchronous. |
| T flip-flop (`q_t`) | `t`, `clk`, `rst` | Toggles on a rising edge when `t=1` and holds when `t=0`. Active-high reset is asynchronous. |

Use a D flip-flop to sample a data bit on an edge, a D latch to track it during a window, and a JK or T flip-flop for successive state changes such as dividing a clock. Initialize a latch through its inputs before relying on its stored value. The warmup supplies an external clock for the edge-triggered models.

## Run the warmup

From the repository root, load one implementation with the shared [warmup script](warmup.commands).

```sh
rtl-lab load examples/flip_flops/flip_flops.sv \
  --script examples/flip_flops/warmup.commands --tui
rtl-lab load examples/flip_flops/flip_flops.vhd \
  --script examples/flip_flops/warmup.commands --tui
```

The script opens the D latch with D high and closes it before changing D. It toggles both the JK and T flip-flops for three rising edges, then asserts reset on a falling edge. At tick 9, `q_d=1` and `q_da=0`, so the synchronous and asynchronous reset paths are visibly different. `q_dl=1` even though `d=0` because the D latch is closed. Run one more tick to see `q_d` clear on the rising edge.

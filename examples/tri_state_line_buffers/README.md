# Tri-state line buffers

[Main README](../../README.md) · [CLI Guide](../../documents/cli.md) · [Python API](../../documents/python.md) · [Simulation Workflows](../../documents/simulation.md) · [Waveforms and Hierarchy](../../documents/waveforms.md) · [Architecture and Validation](../../documents/architecture.md) · [Changelog](../../documents/changelog.md) · [All Examples](../../README.md#examples)

The four outputs compare a direct buffer, a transparent latch, and an independent output-enable stage. No clock is needed.

| Output | When it drives |
| --- | --- |
| `q_direct` | Follows `d` continuously. |
| `q_tri` | Drives `d` when `oe=1` and goes high impedance (`Z`) when `oe=0`. |
| `q_latched` | Follows `d` while `latch_en=1` and holds its last value when `latch_en=0`. |
| `q_latched_tri` | Drives the stored value when `oe=1` and goes to `Z` when `oe=0`. |

Use output enable to disconnect a driver from a shared line. High impedance leaves the line undriven by that output. The latch keeps its value independently of output enable. Establish a known value by opening the latch with a known `d`. Use Icarus or NVC to observe `Z` in this example.

## Run the warmup

From the repository root, load one implementation with the shared [warmup script](warmup.commands).

```sh
rtl-lab load examples/tri_state_line_buffers/tri_state_line_buffers.sv \
  --script examples/tri_state_line_buffers/warmup.commands --tui
rtl-lab load examples/tri_state_line_buffers/tri_state_line_buffers.vhd \
  --script examples/tri_state_line_buffers/warmup.commands --tui
```

The script captures a 1, closes the latch, changes D to 0, then disables the tri-state outputs. At tick 4, `q_direct=0`, `q_latched=1`, and both tri-state outputs are `Z`. Enter `set oe 1` followed by `run 1` to see the direct and stored values drive their lines again.

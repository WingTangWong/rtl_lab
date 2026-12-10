# 3-bit select, 8-output demultiplexer

[Main README](../../README.md) · [CLI Guide](../../documents/cli.md) · [Python API](../../documents/python.md) · [Simulation Workflows](../../documents/simulation.md) · [Waveforms and Hierarchy](../../documents/waveforms.md) · [Architecture and Validation](../../documents/architecture.md) · [Changelog](../../documents/changelog.md) · [All Examples](../../README.md#examples)

The three bits of `sel` select which output receives `data_in`. For example, `sel=010` routes the data to bit 2. The other seven outputs are zero. Hold `data_in` high to use the circuit as a 3-to-8 one-hot decoder.

- `y_direct[7:0]` updates with `sel` or `data_in`.
- `y_latched[7:0]` follows `y_direct` while `latch_en=1` and holds its last value when `latch_en=0`.

Use the direct output for a continuously decoded address. Use the latched output to keep a selection stable while the input changes. No clock or reset is needed. Open the latch with a valid address to establish its initial value.

## Run the warmup

From the repository root, load one implementation with the shared [warmup script](warmup.commands).

```sh
rtl-lab load examples/mux_3_in_8_out/mux_3_in_8_out.sv \
  --script examples/mux_3_in_8_out/warmup.commands --tui
rtl-lab load examples/mux_3_in_8_out/mux_3_in_8_out.vhd \
  --script examples/mux_3_in_8_out/warmup.commands --tui
```

The script routes a 1 to output 2, closes the latch, and changes the address to 5. At tick 3, `y_direct=00100000` and `y_latched=00000100`. Enter `set latch_en 1` then `run 1` to see the held output follow the new address.

`timescale 1ns/1ps

module shift_in_parallel_out (
    input  logic       clk,
    input  logic       rst,
    input  logic       shift_en,
    input  logic       serial_in,
    input  logic       latch_en,
    output logic [7:0] parallel_out,
    output logic [7:0] latched_out
);
    always_ff @(posedge clk) begin
        if (rst) begin
            parallel_out <= '0;
            latched_out <= '0;
        end else begin
            if (shift_en) parallel_out <= {parallel_out[6:0], serial_in};
            if (latch_en) latched_out <= parallel_out;
        end
    end
endmodule

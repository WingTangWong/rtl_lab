`timescale 1ns/1ps

module mux_3_in_8_out (
    input  logic [2:0] sel,
    input  logic       data_in,
    input  logic       latch_en,
    output wire  [7:0] y_direct,
    output logic [7:0] y_latched
);
    // Route one data bit to the output selected by the three address bits.
    assign y_direct = {7'b0, data_in} << sel;

    always_latch begin
        if (latch_en) y_latched <= y_direct;
    end
endmodule

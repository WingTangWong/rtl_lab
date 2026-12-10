`timescale 1ns/1ps

module parallel_in_shift_out (
    input  logic       clk,
    input  logic       rst,
    input  logic       load,
    input  logic       shift_en,
    input  logic       latch_en,
    input  logic [7:0] parallel_in,
    output wire        serial_out,
    output logic       latched_out
);
    logic [7:0] shift_register;

    assign serial_out = shift_register[7];

    always_ff @(posedge clk) begin
        if (rst) begin
            shift_register <= '0;
            latched_out <= 1'b0;
        end else begin
            if (load)          shift_register <= parallel_in;
            else if (shift_en) shift_register <= {shift_register[6:0], 1'b0};
            if (latch_en)     latched_out <= serial_out;
        end
    end
endmodule

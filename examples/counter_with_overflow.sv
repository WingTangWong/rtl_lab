`timescale 1ns/1ps
module counter_with_overflow (
    input  logic clk,
    input  logic rst,
    input  logic en,
    output logic [3:0] count,
    output logic overflow
);
    logic [4:0] next_count;

    assign next_count = {1'b0, count} + 5'd1;

    always_ff @(posedge clk) begin
        if (rst) begin
            count    <= 4'd0;
            overflow <= 1'b0;
        end else if (en) begin
            count    <= next_count[3:0];
            overflow <= next_count[4];
        end else begin
            overflow <= 1'b0;
        end
    end
endmodule

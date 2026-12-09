`timescale 1ns/1ps

module tick_tock_overflows (
    input  logic       overflow,
    input  logic       rst_n,
    input  logic       en_n,
    output logic [7:0] overflow_count
);
    always_ff @(posedge overflow or negedge rst_n) begin
        if (!rst_n) begin
            overflow_count <= 8'd0;
        end else if (!en_n) begin
            overflow_count <= overflow_count + 8'd1;
        end
    end
endmodule

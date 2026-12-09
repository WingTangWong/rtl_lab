`timescale 1ns/1ps

module tick_tock_counter (
    input  logic       clk,
    input  logic       rst_n,
    input  logic       en_n,
    output logic [7:0] count,
    output logic       overflow
);
    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            count    <= 8'd0;
            overflow <= 1'b0;
        end else begin
            overflow <= 1'b0;
            if (!en_n) begin
                count    <= count + 8'd1;
                overflow <= &count;
            end
        end
    end
endmodule

`timescale 1ns/1ps

module tick_tock (
    input  logic       rst_n,
    input  logic       en_n,
    output wire        q,
    output wire        q_n,
    output wire  [7:0] count,
    output wire        overflow,
    output wire  [7:0] overflow_count
);
    tick_tock_clock u_clock (
        .rst_n(rst_n),
        .en_n(en_n),
        .q(q),
        .q_n(q_n)
    );

    tick_tock_counter u_counter (
        .clk(q),
        .rst_n(rst_n),
        .en_n(en_n),
        .count(count),
        .overflow(overflow)
    );

    tick_tock_overflows u_overflows (
        .overflow(overflow),
        .rst_n(rst_n),
        .en_n(en_n),
        .overflow_count(overflow_count)
    );
endmodule

`timescale 1ns/1ps

module tick_tock_clock (
    input  logic rst_n,
    input  logic en_n,
    output logic q,
    output wire  q_n
);
    // Ten RTL Lab ticks at the default resolution of 1 ns per tick.
    localparam time HALF_PERIOD = 10ns;

    assign q_n = ~q;

    initial begin
        q = 1'b0;
        forever begin
            while (rst_n !== 1'b1 || en_n !== 1'b0) begin
                if (rst_n === 1'b0) q = 1'b0;
                @(rst_n or en_n);
            end
            fork : enabled_clock
                begin
                    forever begin
                        #HALF_PERIOD;
                        if (rst_n === 1'b1 && en_n === 1'b0) q = ~q;
                    end
                end
                begin
                    wait (rst_n !== 1'b1 || en_n !== 1'b0);
                end
            join_any
            disable enabled_clock;
        end
    end
endmodule

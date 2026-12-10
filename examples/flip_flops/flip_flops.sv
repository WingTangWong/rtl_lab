`timescale 1ns/1ps

module flip_flops (
    input  logic clk,
    input  logic rst,
    input  logic s,
    input  logic r,
    input  logic gate,
    input  logic d,
    input  logic j,
    input  logic k,
    input  logic t,
    output logic q_sr,   q_sr_n,
    output logic q_dl,   q_dl_n,
    output logic q_d,    q_d_n,
    output logic q_da,   q_da_n,
    output logic q_jk,   q_jk_n,
    output logic q_t,    q_t_n
);
    // Active-high SR latch. Mark the forbidden input combination unknown.
    always_latch begin
        case ({s, r})
            2'b01: q_sr <= 1'b0;
            2'b10: q_sr <= 1'b1;
            2'b00: ; // Hold.
            default: q_sr <= 1'bx;
        endcase
    end

    always_latch begin
        if (gate) q_dl <= d;
    end

    always_ff @(posedge clk) begin
        if (rst) q_d <= 1'b0;
        else     q_d <= d;
    end

    always_ff @(posedge clk or posedge rst) begin
        if (rst) q_da <= 1'b0;
        else     q_da <= d;
    end

    always_ff @(posedge clk or posedge rst) begin
        if (rst) q_jk <= 1'b0;
        else begin
            case ({j, k})
                2'b01: q_jk <= 1'b0;
                2'b10: q_jk <= 1'b1;
                2'b11: q_jk <= ~q_jk;
                2'b00: ; // Hold.
                default: q_jk <= 1'bx;
            endcase
        end
    end

    always_ff @(posedge clk or posedge rst) begin
        if (rst)    q_t <= 1'b0;
        else if (t) q_t <= ~q_t;
    end

    assign q_sr_n = ~q_sr;
    assign q_dl_n = ~q_dl;
    assign q_d_n  = ~q_d;
    assign q_da_n = ~q_da;
    assign q_jk_n = ~q_jk;
    assign q_t_n  = ~q_t;
endmodule

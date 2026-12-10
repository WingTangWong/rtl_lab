`timescale 1ns/1ps

module tri_state_line_buffers (
    input  logic d,
    input  logic latch_en,
    input  logic oe,
    output wire  q_direct,
    output wire  q_tri,
    output logic q_latched,
    output wire  q_latched_tri
);
    always_latch begin
        if (latch_en) q_latched <= d;
    end

    assign q_direct = d;
    assign q_tri = oe ? d : 1'bz;
    assign q_latched_tri = oe ? q_latched : 1'bz;
endmodule

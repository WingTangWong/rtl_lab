module counter (
    input  logic       clk,
    input  logic       rst,
    input  logic       en,
    output logic [3:0] count
);

    logic [3:0] next_count;
    assign next_count = count + 4'd1;


    always_ff @(posedge clk) begin
        if (rst)
            count <= 4'b0000;
        else if (en)
            count <= next_count;
    end

endmodule

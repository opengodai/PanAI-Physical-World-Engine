// Signed INT8 multiply-accumulate array with one-cycle operand hops.
module panai_systolic_int8 #(parameter int N = 4) (
    input logic clk, reset,
    input logic signed [7:0] west [N],
    input logic signed [7:0] north [N],
    input logic [N-1:0] west_valid, north_valid,
    output logic signed [31:0] sum [N][N],
    output logic [N-1:0] mac_valid [N]
);
    logic signed [7:0] east [N][N], south [N][N];
    logic east_valid [N][N], south_valid [N][N];

    for (genvar row = 0; row < N; row++) begin : rows
        for (genvar col = 0; col < N; col++) begin : cols
            wire signed [7:0] a, b;
            wire a_valid, b_valid;
            if (col == 0) begin
                assign a = west[row];
                assign a_valid = west_valid[row];
            end else begin
                assign a = east[row][col-1];
                assign a_valid = east_valid[row][col-1];
            end
            if (row == 0) begin
                assign b = north[col];
                assign b_valid = north_valid[col];
            end else begin
                assign b = south[row-1][col];
                assign b_valid = south_valid[row-1][col];
            end

            wire signed [15:0] product = a * b;
            always_ff @(posedge clk) begin
                if (reset) begin
                    east[row][col] <= '0;
                    south[row][col] <= '0;
                    east_valid[row][col] <= 0;
                    south_valid[row][col] <= 0;
                    mac_valid[row][col] <= 0;
                    sum[row][col] <= '0;
                end else begin
                    east[row][col] <= a;
                    south[row][col] <= b;
                    east_valid[row][col] <= a_valid;
                    south_valid[row][col] <= b_valid;
                    mac_valid[row][col] <= a_valid && b_valid;
                    if (a_valid && b_valid)
                        sum[row][col] <= sum[row][col] + {{16{product[15]}}, product};
                end
            end
        end
    end
endmodule

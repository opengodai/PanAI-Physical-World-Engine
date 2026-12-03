module tb;
    localparam int N = 4;
    logic clk, reset;
    logic signed [7:0] west [N], north [N];
    logic [N-1:0] west_valid, north_valid;
    wire signed [31:0] sum [N][N];
    wire [N-1:0] mac_valid [N];
    int signed a [N][N], b [N][N];

    panai_systolic_int8 #(.N(N)) dut (.*);

    task automatic tick;
        #5 clk = 1;
        #5 clk = 0;
    endtask

    initial begin
        clk = 0;
        for (int test = 0; test < 4; test++) begin
            for (int row = 0; row < N; row++)
                for (int col = 0; col < N; col++) begin
                    case (test)
                        0: begin a[row][col] = 3*row + col - 6;
                                 b[row][col] = 2*col - row + 1; end
                        1: begin a[row][col] = (row == col) ? 127 : -128;
                                 b[row][col] = (row == col) ? -128 : 127; end
                        2: begin a[row][col] = 0; b[row][col] = row + col; end
                        3: begin a[row][col] = (row == col) ? 1 : 0;
                                 b[row][col] = 11*row - 13*col; end
                    endcase
                    $display("INPUT,%0d,%0d,%0d,%0d,%0d", test,row,col,a[row][col],b[row][col]);
                end

            reset = 1;
            west_valid = '0;
            north_valid = '0;
            tick();
            reset = 0;
            for (int cycle = 0; cycle < 3*N-2; cycle++) begin
                for (int lane = 0; lane < N; lane++) begin
                    int k;
                    k = cycle-lane;
                    west_valid[lane] = (k >= 0) && (k < N);
                    north_valid[lane] = west_valid[lane];
                    west[lane] = west_valid[lane] ? 8'(a[lane][k]) : '0;
                    north[lane] = north_valid[lane] ? 8'(b[k][lane]) : '0;
                end
                tick();
                for (int row = 0; row < N; row++)
                    for (int col = 0; col < N; col++) begin
                        int expected, k;
                        expected = 0;
                        k = cycle-row-col;
                        for (int item = 0; item < N; item++)
                            if (item <= k)
                                expected += a[row][item]*b[item][col];
                        if (sum[row][col] !== expected || mac_valid[row][col] !== ((k >= 0) && (k < N)))
                            $fatal(1,"cycle %0d tile %0d,%0d expected %0d got %0d",cycle,row,col,expected,sum[row][col]);
                        $display("TILE,%0d,%0d,%0d,%0d,%0d,%0d",
                                 test,cycle,row,col,mac_valid[row][col],sum[row][col]);
                    end
            end
        end
        $display("PANAI_PASS");
        $finish;
    end
endmodule

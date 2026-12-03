module tb;
    logic clk = 0;
    task automatic tick;
        #5 clk = 1;
        #5 clk = 0;
    endtask

    logic cpu_reset, override_instruction;
    logic [31:0] override_word, instruction, load_data, pc, address, store_data, wb_data;
    logic load, store, halted, illegal, wb;
    logic [4:0] rd;
    logic [31:0] scratch_word;
    panai_rv32i_demo cpu (
        .clk, .reset(cpu_reset), .instruction, .load_data, .pc,
        .data_address(address), .store_data, .load, .store, .halted, .illegal,
        .writeback(wb), .destination(rd), .writeback_data(wb_data)
    );
    function automatic logic [31:0] op_i(int offset, int source, int dest, int format, logic [6:0] op);
        return {offset[11:0],source[4:0],format[2:0],dest[4:0],op};
    endfunction
    function automatic logic [31:0] op_r(int hi, int s1, int s2, int dest, int sub);
        return {hi[6:0],s2[4:0],s1[4:0],sub[2:0],dest[4:0],7'h33};
    endfunction
    function automatic logic [31:0] branch(int imm, int s1, int s2, bit ne);
        return {imm[12],imm[10:5],s2[4:0],s1[4:0],2'b00,ne,imm[4:1],imm[11],7'h63};
    endfunction
    always_comb begin
        case (pc)
            0: instruction = op_i(12,0,1,0,7'h13);
            4: instruction = op_i(-3,0,2,0,7'h13);
            8: instruction = op_r(0,1,2,3,0);
            12: instruction = 32'h0030_2023;
            16: instruction = op_i(0,0,4,2,7'h03);
            20: instruction = branch(8,4,3,0);
            28: instruction = op_r(32,1,4,5,0);
            32: instruction = op_r(0,5,5,6,1);
            36: instruction = op_r(0,6,4,7,4);
            40: instruction = branch(8,7,6,1);
            48: instruction = op_i(1,0,0,0,7'h13);
            52: instruction = op_i(2,0,8,0,7'h13);
            56: instruction = op_i(-1,8,8,0,7'h13);
            60: instruction = branch(-4,8,0,1);
            64: instruction = 32'h0010_0073;
            default: instruction = '1;
        endcase
        if (override_instruction) instruction = override_word;
    end
    assign load_data = scratch_word;
    always_ff @(posedge clk)
        if (cpu_reset) scratch_word <= 0;
        else if (store) scratch_word <= store_data;

    logic gpu_reset, issue;
    logic [2:0] gpu_instruction;
    logic [1:0] select_mask;
    logic [7:0] enable_mask, active, predicate;
    logic signed [15:0] x [8], y [8];
    wire signed [31:0] value [8];
    panai_simt_demo gpu (.clk, .reset(gpu_reset), .issue, .instruction(gpu_instruction),
                        .select_mask, .enable_mask, .x, .y, .value, .active, .predicate);

    localparam int N=8;
    logic tpu_reset;
    logic signed [7:0] west [N], north [N];
    logic [N-1:0] west_valid, north_valid;
    wire signed [31:0] sum [N][N];
    wire [N-1:0] mac_valid [N];
    panai_systolic_int8 #(.N(N)) tpu (.clk, .reset(tpu_reset), .west, .north,
                                     .west_valid, .north_valid, .sum, .mac_valid);
    function automatic int a(int row, int k);
        return 2*row+k-10;
    endfunction
    function automatic int b(int k, int col);
        return col-2*k+4;
    endfunction

    initial begin
        const int expected_pc [17] = '{0,4,8,12,16,20,28,32,36,40,48,52,56,60,56,60,64};
        const int expected_rd [17] = '{1,2,3,0,4,0,5,6,7,0,0,8,8,0,8,0,0};
        const int expected_wb [17] = '{12,-3,9,0,9,0,3,24,17,0,0,2,1,0,0,0,0};
        int golden [8];
        bit [7:0] expected_active, golden_predicate;
        cpu_reset=1;
        gpu_reset=1;
        tpu_reset=1;
        issue=0;
        west_valid=0;
        north_valid=0;
        tick();
        cpu_reset=0;
        for (int cycle=0; cycle<17; cycle++) begin
            #1;
            if (int'(pc) != expected_pc[cycle] || wb != (expected_rd[cycle] != 0) ||
                (wb && (int'(rd) != expected_rd[cycle] || int'(wb_data) != expected_wb[cycle])) ||
                load != (cycle == 4) || store != (cycle == 3) ||
                ((load || store) && address != 0))
                $fatal(1,"CPU mismatch at cycle %0d",cycle);
            $display("CPU,%0d,%0d,%08x,%0d,%0d,%0d,%0d",cycle,pc,instruction,wb,
                     rd,$signed(wb_data),store);
            tick();
        end
        if (!halted || illegal || scratch_word != 9) $fatal(1,"CPU terminal check failed");
        override_instruction=1;
        override_word=32'hffff_ffff;
        cpu_reset=1;
        tick();
        cpu_reset=0;
        tick();
        if (!halted || !illegal || pc != 0) $fatal(1,"Unsupported opcode was accepted");
        cpu_reset=1;

        gpu_reset=0;
        golden_predicate=0;
        for (int step=0; step<6; step++) begin
            issue=1;
            enable_mask = step == 3 ? 8'hba : 8'hff;
            select_mask = step == 1 ? 1 : step == 2 ? 2 : 0;
            gpu_instruction = step == 0 ? 0 : step == 1 ? 1 : step == 2 ? 2 : 3;
            expected_active = select_mask == 1 ? enable_mask & golden_predicate :
                              select_mask == 2 ? enable_mask & ~golden_predicate : enable_mask;
            for (int lane=0; lane<8; lane++) begin
                x[lane]=16'(3*lane-10+step);
                y[lane]=16'(6-lane);
                if (expected_active[lane])
                    case (gpu_instruction)
                        0: golden_predicate[lane]=x[lane]<y[lane];
                        1: golden[lane]=32'(x[lane])+32'(y[lane]);
                        2: golden[lane]=32'(x[lane])*32'(y[lane]);
                        3: golden[lane]+=32'(x[lane]);
                        default: $fatal(1,"Unexpected GPU opcode");
                    endcase
            end
            tick();
            if (active !== expected_active || predicate !== golden_predicate)
                $fatal(1,"GPU mask mismatch");
            for (int lane=0; lane<8; lane++) begin
                if (value[lane] !== golden[lane]) $fatal(1,"GPU lane mismatch");
                $display("GPU,%0d,%0d,%0d,%0d,%0d",step,gpu_instruction,lane,active[lane],value[lane]);
            end
        end
        issue=0;
        gpu_reset=1;

        tpu_reset=0;
        for (int cycle=0; cycle<3*N-2; cycle++) begin
            for (int lane=0; lane<N; lane++) begin
                int k;
                k=cycle-lane;
                west_valid[lane]=(k>=0)&&(k<N);
                north_valid[lane]=west_valid[lane];
                west[lane]=west_valid[lane] ? 8'(a(lane,k)) : '0;
                north[lane]=north_valid[lane] ? 8'(b(k,lane)) : '0;
            end
            tick();
            for (int row=0; row<N; row++)
                for (int col=0; col<N; col++) begin
                    int partial,k;
                    k=cycle-row-col;
                    partial=0;
                    for (int i=0; i<N; i++)
                        if (i<=k) partial+=a(row,i)*b(i,col);
                    if (sum[row][col] !== partial || mac_valid[row][col] !== ((k>=0)&&(k<N)))
                        $fatal(1,"TPU partial sum mismatch");
                    $display("TPU,%0d,%0d,%0d,%0d,%0d",cycle,row,col,mac_valid[row][col],sum[row][col]);
                end
        end
        $display("PANAI_ARCHITECTURES_PASS");
        $finish;
    end
endmodule

// Three reference datapaths for functional architecture comparison.
module panai_rv32i_demo (
    input logic clk, reset,
    input logic [31:0] instruction, load_data,
    output logic [31:0] pc, data_address, store_data,
    output logic load, store, halted, illegal,
    output logic writeback,
    output logic [4:0] destination,
    output logic [31:0] writeback_data
);
    logic [31:0] gpr [32];
    logic [31:0] next_pc, a, b, i_imm, s_imm, b_imm;
    logic stop, fault;

    always_comb begin
        a = gpr[instruction[19:15]];
        b = gpr[instruction[24:20]];
        i_imm = {{20{instruction[31]}}, instruction[31:20]};
        s_imm = {{20{instruction[31]}}, instruction[31:25], instruction[11:7]};
        b_imm = {{19{instruction[31]}}, instruction[31], instruction[7],
                 instruction[30:25], instruction[11:8], 1'b0};
        next_pc = pc + 4;
        destination = instruction[11:7];
        data_address = 0;
        store_data = b;
        writeback_data = 0;
        writeback = 0;
        load = 0;
        store = 0;
        stop = 0;
        fault = 0;
        if (!reset && !halted) begin
            case (instruction[6:0])
                7'h13: begin
                    if (instruction[14:12] == 0) begin
                        writeback = 1;
                        writeback_data = a + i_imm;
                    end else fault = 1;
                end
                7'h33: begin
                    writeback = 1;
                    case ({instruction[31:25], instruction[14:12]})
                        10'b0000000_000: writeback_data = a+b;
                        10'b0100000_000: writeback_data = a-b;
                        10'b0000000_100: writeback_data = a^b;
                        10'b0000000_001: writeback_data = a<<b[4:0];
                        default: fault = 1;
                    endcase
                end
                7'h03: begin
                    data_address = a+i_imm;
                    if (instruction[14:12] == 2 && data_address[1:0] == 0) begin
                        load = 1;
                        writeback = 1;
                        writeback_data = load_data;
                    end else fault = 1;
                end
                7'h23: begin
                    data_address = a+s_imm;
                    if (instruction[14:12] == 2 && data_address[1:0] == 0) store = 1;
                    else fault = 1;
                end
                7'h63: begin
                    case (instruction[14:12])
                        0: if (a == b) next_pc = pc+b_imm;
                        1: if (a != b) next_pc = pc+b_imm;
                        default: fault = 1;
                    endcase
                    if (next_pc[1:0] != 0) fault = 1;
                end
                7'h73: begin
                    if (instruction == 32'h0010_0073) stop = 1;
                    else fault = 1;
                end
                default: fault = 1;
            endcase
        end
        writeback = writeback && !fault && destination != 0;
    end

    always_ff @(posedge clk) begin
        if (reset) begin
            pc <= 0;
            halted <= 0;
            illegal <= 0;
            for (int r = 0; r < 32; r++) gpr[r] <= 0;
        end else if (!halted) begin
            if (fault || stop) begin
                halted <= 1;
                illegal <= fault;
            end else begin
                pc <= next_pc;
                if (writeback) gpr[destination] <= writeback_data;
            end
        end
    end
endmodule

module panai_simt_demo #(parameter int LANES = 8) (
    input logic clk, reset, issue,
    input logic [2:0] instruction,
    input logic [1:0] select_mask,
    input logic [LANES-1:0] enable_mask,
    input logic signed [15:0] x [LANES], y [LANES],
    output logic signed [31:0] value [LANES],
    output logic [LANES-1:0] active, predicate
);
    logic [LANES-1:0] execute;
    always_comb begin
        case (select_mask)
            0: execute = enable_mask;
            1: execute = enable_mask & predicate;
            2: execute = enable_mask & ~predicate;
            default: execute = 0;
        endcase
    end
    always_ff @(posedge clk) begin
        if (reset) begin
            active <= 0;
            predicate <= 0;
            for (int lane = 0; lane < LANES; lane++) value[lane] <= 0;
        end else begin
            active <= issue ? execute : '0;
            if (issue)
                for (int lane = 0; lane < LANES; lane++) begin
                    if (execute[lane])
                        case (instruction)
                            0: predicate[lane] <= x[lane] < y[lane];
                            1: value[lane] <= 32'(x[lane]) + 32'(y[lane]);
                            2: value[lane] <= x[lane] * y[lane];
                            3: value[lane] <= value[lane] + 32'(x[lane]);
                            default: begin end
                        endcase
                end
        end
    end
endmodule

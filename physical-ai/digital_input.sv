`timescale 1ps/1ps

module panai_debounce #(
    parameter int unsigned STABLE_CYCLES = 3
) (
    input  logic clk,
    input  logic reset,
    input  logic async_input,
    output logic synchronized,
    output logic filtered
);
    logic first_stage;
    int unsigned waiting_cycles;

    always_ff @(posedge clk) begin
        if (reset) begin
            first_stage <= 0;
            synchronized <= 0;
            filtered <= 0;
            waiting_cycles <= 0;
        end else begin
            first_stage <= async_input;
            synchronized <= first_stage;
            if (synchronized == filtered) begin
                waiting_cycles <= 0;
            end else if (waiting_cycles == STABLE_CYCLES - 1) begin
                filtered <= synchronized;
                waiting_cycles <= 0;
            end else begin
                waiting_cycles <= waiting_cycles + 1;
            end
        end
    end
endmodule

module tb #(
    parameter int unsigned STABLE_CYCLES = 3,
    parameter time SAMPLE_PERIOD_PS = 100000000
);
    logic clk = 0;
    logic reset = 1;
    logic async_input = 0;
    logic synchronized;
    logic filtered;
    int input_file, output_file, bit_value, index;
    time origin;
    panai_debounce #(.STABLE_CYCLES(STABLE_CYCLES)) dut (.*);

    initial begin
        input_file = $fopen("digital-stimulus.txt", "r");
        output_file = $fopen("digital-native.csv", "w");
        if (input_file == 0 || output_file == 0) $fatal(1, "Could not open digital test files");
        $fdisplay(output_file, "cycle,sampleTimePs,input,synchronized,filtered");
        #1 clk = 1;
        #1 clk = 0;
        reset = 0;
        index = 0;
        origin = $time;
        #1;
        while ($fscanf(input_file, "%d", bit_value) == 1) begin
            if (bit_value != 0 && bit_value != 1) $fatal(1, "Invalid digital stimulus");
            #(SAMPLE_PERIOD_PS - 2);
            async_input = (bit_value == 1);
            #1 clk = 1;
            #1 $fdisplay(output_file, "%0d,%0d,%0d,%0d,%0d", index, $time - origin - 1,
                         async_input, synchronized, filtered);
            clk = 0;
            index++;
        end
        $fclose(input_file);
        $fclose(output_file);
        $finish;
    end
endmodule

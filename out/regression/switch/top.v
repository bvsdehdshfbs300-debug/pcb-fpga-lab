module top(
    input wire clk_i, rst_i, key_i, sw_i,
    output wire led_o, spare_o,
    output wire [6:0] seg_o,
    output wire digit_o,
    output wire [3:0] count_o,
    output wire stable_o
);
    // Either input alone lights the LED. Both together switch it off.
    assign led_o = key_i ^ sw_i;
    assign spare_o = 1'b0;
    assign seg_o = 7'b0;
    assign digit_o = 1'b0;
    assign count_o = 4'b0;
    assign stable_o = key_i;
endmodule

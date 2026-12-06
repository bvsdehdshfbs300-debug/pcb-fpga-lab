`timescale 1ns/1ns
module tb;
reg clk_i;
reg rst_i;
reg key_i;
reg sw_i;
wire led_o;
wire spare_o;
wire [6:0] seg_o;
wire digit_o;
wire [3:0] count_o;
wire stable_o;
top dut(.clk_i(clk_i), .rst_i(rst_i), .key_i(key_i), .sw_i(sw_i), .led_o(led_o), .spare_o(spare_o), .seg_o(seg_o), .digit_o(digit_o), .count_o(count_o), .stable_o(stable_o));
integer tick;
initial begin
tick=0; clk_i=0; rst_i=1; key_i=0; sw_i=0;
#1 clk_i=1;
#1 clk_i=0; rst_i=0; $dumpfile("golden.vcd"); $dumpvars(0,dut);
$strobe("S %0d %b %b %b %b %b %b %b %b %b %b", tick, clk_i, rst_i, key_i, sw_i, led_o, spare_o, seg_o, digit_o, count_o, stable_o);
repeat (1) begin
#1 clk_i=0; key_i=1'b1; tick=tick+1;
$strobe("S %0d %b %b %b %b %b %b %b %b %b %b", tick, clk_i, rst_i, key_i, sw_i, led_o, spare_o, seg_o, digit_o, count_o, stable_o);
#1 clk_i=1; tick=tick+1;
$strobe("S %0d %b %b %b %b %b %b %b %b %b %b", tick, clk_i, rst_i, key_i, sw_i, led_o, spare_o, seg_o, digit_o, count_o, stable_o);
end
repeat (1) begin
#1 clk_i=0; key_i=1'b0; tick=tick+1;
$strobe("S %0d %b %b %b %b %b %b %b %b %b %b", tick, clk_i, rst_i, key_i, sw_i, led_o, spare_o, seg_o, digit_o, count_o, stable_o);
#1 clk_i=1; tick=tick+1;
$strobe("S %0d %b %b %b %b %b %b %b %b %b %b", tick, clk_i, rst_i, key_i, sw_i, led_o, spare_o, seg_o, digit_o, count_o, stable_o);
end
repeat (1) begin
#1 clk_i=0; key_i=1'b1; tick=tick+1;
$strobe("S %0d %b %b %b %b %b %b %b %b %b %b", tick, clk_i, rst_i, key_i, sw_i, led_o, spare_o, seg_o, digit_o, count_o, stable_o);
#1 clk_i=1; tick=tick+1;
$strobe("S %0d %b %b %b %b %b %b %b %b %b %b", tick, clk_i, rst_i, key_i, sw_i, led_o, spare_o, seg_o, digit_o, count_o, stable_o);
end
repeat (1) begin
#1 clk_i=0; key_i=1'b0; tick=tick+1;
$strobe("S %0d %b %b %b %b %b %b %b %b %b %b", tick, clk_i, rst_i, key_i, sw_i, led_o, spare_o, seg_o, digit_o, count_o, stable_o);
#1 clk_i=1; tick=tick+1;
$strobe("S %0d %b %b %b %b %b %b %b %b %b %b", tick, clk_i, rst_i, key_i, sw_i, led_o, spare_o, seg_o, digit_o, count_o, stable_o);
end
repeat (3) begin
#1 clk_i=0; key_i=1'b1; tick=tick+1;
$strobe("S %0d %b %b %b %b %b %b %b %b %b %b", tick, clk_i, rst_i, key_i, sw_i, led_o, spare_o, seg_o, digit_o, count_o, stable_o);
#1 clk_i=1; tick=tick+1;
$strobe("S %0d %b %b %b %b %b %b %b %b %b %b", tick, clk_i, rst_i, key_i, sw_i, led_o, spare_o, seg_o, digit_o, count_o, stable_o);
end
repeat (1) begin
#1 clk_i=0;  tick=tick+1;
$strobe("S %0d %b %b %b %b %b %b %b %b %b %b", tick, clk_i, rst_i, key_i, sw_i, led_o, spare_o, seg_o, digit_o, count_o, stable_o);
#1 clk_i=1; tick=tick+1;
$strobe("S %0d %b %b %b %b %b %b %b %b %b %b", tick, clk_i, rst_i, key_i, sw_i, led_o, spare_o, seg_o, digit_o, count_o, stable_o);
end
repeat (4) begin
#1 clk_i=0;  tick=tick+1;
$strobe("S %0d %b %b %b %b %b %b %b %b %b %b", tick, clk_i, rst_i, key_i, sw_i, led_o, spare_o, seg_o, digit_o, count_o, stable_o);
#1 clk_i=1; tick=tick+1;
$strobe("S %0d %b %b %b %b %b %b %b %b %b %b", tick, clk_i, rst_i, key_i, sw_i, led_o, spare_o, seg_o, digit_o, count_o, stable_o);
end
repeat (4) begin
#1 clk_i=0; key_i=1'b0; tick=tick+1;
$strobe("S %0d %b %b %b %b %b %b %b %b %b %b", tick, clk_i, rst_i, key_i, sw_i, led_o, spare_o, seg_o, digit_o, count_o, stable_o);
#1 clk_i=1; tick=tick+1;
$strobe("S %0d %b %b %b %b %b %b %b %b %b %b", tick, clk_i, rst_i, key_i, sw_i, led_o, spare_o, seg_o, digit_o, count_o, stable_o);
end
#1 $finish;
end
endmodule

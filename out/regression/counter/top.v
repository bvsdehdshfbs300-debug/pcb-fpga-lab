module top(
    input wire clk_i, rst_i, key_i, sw_i,
    output wire led_o, spare_o,
    output wire [6:0] seg_o,
    output wire digit_o,
    output wire [3:0] count_o,
    output wire stable_o
);
    reg [1:0] samples;
    reg stable;
    reg [3:0] count;
    reg [6:0] segments;

    // Four consecutive opposite samples confirm a change. Count presses only.
    always @(posedge clk_i) begin
        if (rst_i) begin
            samples <= 2'd0;
            stable <= 1'b0;
            count <= 4'd0;
        end else if (key_i == stable) begin
            samples <= 2'd0;
        end else if (samples == 2'd3) begin
            stable <= key_i;
            samples <= 2'd0;
            if (key_i)
                count <= (count == 4'd9) ? 4'd0 : count + 4'd1;
        end else begin
            samples <= samples + 2'd1;
        end
    end

    // Common cathode, active high. Bit zero is segment a.
    always @* begin
        case (count)
            4'd0: segments = 7'h3f;
            4'd1: segments = 7'h06;
            4'd2: segments = 7'h5b;
            4'd3: segments = 7'h4f;
            4'd4: segments = 7'h66;
            4'd5: segments = 7'h6d;
            4'd6: segments = 7'h7d;
            4'd7: segments = 7'h07;
            4'd8: segments = 7'h7f;
            4'd9: segments = 7'h6f;
            default: segments = 7'h00;
        endcase
    end
    assign stable_o = stable;
    assign count_o = count;
    assign led_o = stable;
    assign spare_o = 1'b0;
    assign seg_o = segments;
    assign digit_o = 1'b1;
endmodule

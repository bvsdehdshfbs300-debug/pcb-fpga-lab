#include "Vtop.h"
#include "verilated.h"
#include <iostream>

static void sample(const Vtop& model) {
    std::cout << ' ' << unsigned(model.led_o)
              << ' ' << unsigned(model.spare_o)
              << ' ' << unsigned(model.seg_o)
              << ' ' << unsigned(model.digit_o)
              << ' ' << unsigned(model.count_o)
              << ' ' << unsigned(model.stable_o);
}

int main() {
    VerilatedContext context;
    context.threads(1);
    context.randReset(0);
    Vtop model{&context};
    // Start in a reproducible state with one synchronous reset edge.
    model.clk_i = 0;
    model.key_i = model.sw_i = 0;
    model.rst_i = 1;
    model.eval();
    model.clk_i = 1;
    model.eval();
    model.clk_i = model.rst_i = 0;
    model.eval();
    std::cout << "READY";
    sample(model);
    std::cout << std::endl;

    unsigned reset, key, sw, cycles;
    while (std::cin >> reset >> key >> sw >> cycles) {
        model.rst_i = reset;
        model.key_i = key;
        model.sw_i = sw;
        for (unsigned cycle = 0; cycle < cycles; ++cycle) {
            model.clk_i = 0;
            model.eval();
            sample(model);
            context.timeInc(1);
            model.clk_i = 1;
            model.eval();
            sample(model);
            context.timeInc(1);
        }
        std::cout << std::endl;
    }
    model.final();
}

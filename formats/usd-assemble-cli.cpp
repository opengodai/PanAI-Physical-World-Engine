#include "usd-assembly.hpp"
#include <iostream>

int main(int argc, char** argv) {
    if (argc < 3) {
        std::cerr << "Usage: panai-usd-assemble OUTPUT.usda ASSET.usd [ASSET.usd ...]\n";
        return 64;
    }
    try {
        panai::assembleUsd(argv[1], {argv + 2, argv + argc});
        return 0;
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 65;
    }
}

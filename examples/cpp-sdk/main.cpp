#include <panai-engine.hpp>
#include <iostream>

int main(int argc, char** argv) {
    const panai::Engine engine;
    std::cout << "CUDA devices: " << engine.cudaDeviceCount() << '\n';
    if (argc == 1) return 0;
    if (argc != 2) return 64;
    try {
        const auto samples = engine.sampleNanoVdbBatch(argv[1], {{30,0,0}, {32,0,0}, {34,0,0}});
        for (float value : samples.values) std::cout << value << '\n';
        return 0;
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 65;
    }
}

#include <panai-engine.hpp>
#include <panai/casting.hpp>
#include <iostream>
#include <string_view>

int main(int argc, char** argv) {
    const panai::Engine engine;
    std::cout << "CUDA devices: " << engine.cudaDeviceCount() << '\n';
    if (argc == 1) return 0;
    if (argc != 2) return 64;
    try {
        if (std::string_view(argv[1]) == "--casting") {
            const auto feeds = panai::casting::sizeFeeds(1600., 880., 0.2, 0.5, 1.1, 1.5);
            const double porosity = panai::casting::measuredPorosity(50., 0.25);
            std::cout << panai::engineVersion << " gateAreaMm2=" << feeds.gateAreaMm2
                      << " measuredPorosity=" << porosity << '\n';
            return feeds.gateAreaMm2 == 16. && porosity == 0.005 ? 0 : 1;
        }
        const auto samples = engine.sampleNanoVdbBatch(argv[1], {{30,0,0}, {32,0,0}, {34,0,0}});
        for (float value : samples.values) std::cout << value << '\n';
        return 0;
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 65;
    }
}

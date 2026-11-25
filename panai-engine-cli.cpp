#include "panai-engine.hpp"
#include <charconv>
#include <iostream>
#include <stdexcept>
#include <string_view>

namespace {
int coordinate(std::string_view text) {
    int value = 0;
    const auto parsed = std::from_chars(text.data(), text.data() + text.size(), value);
    if (parsed.ec != std::errc{} || parsed.ptr != text.data() + text.size())
        throw std::invalid_argument("voxel coordinates must be integers");
    return value;
}

const char* name(bim::Backend backend) {
    switch (backend) {
        case bim::Backend::cpu: return "cpu";
        case bim::Backend::cuda: return "cuda";
        default: return "unavailable";
    }
}
}

int main(int argc, char** argv) {
    try {
        const panai::Engine engine;
        const std::string_view command = argc > 1 ? argv[1] : "capabilities";
        if (command == "capabilities" && argc <= 2) {
            std::cout << "{\"engine\":\"" << panai::engineName << "\",\"version\":\"" << panai::engineVersion
                      << "\",\"meshBoolean\":\"" << name(engine.backendFor(bim::Job::meshBoolean))
                      << "\",\"sparseVolumeQuery\":\"" << name(engine.backendFor(bim::Job::sparseVolumeQuery)) << "\"}\n";
            return 0;
        }
        if (command == "sample-nvdb" && argc == 6) {
            const auto samples = engine.sampleNanoVdb(argv[2], {{coordinate(argv[3]), coordinate(argv[4]), coordinate(argv[5])}});
            std::cout << "{\"backend\":\"cuda\",\"value\":" << samples.front() << "}\n";
            return 0;
        }
        std::cerr << "Usage: panai-physical-world-engine [capabilities | sample-nvdb FILE X Y Z]\n";
        return 2;
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}

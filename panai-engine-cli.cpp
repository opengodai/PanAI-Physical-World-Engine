#include "panai-engine.hpp"
#include "commands.hpp"
#include "mesh-protocol.hpp"
#include <charconv>
#include <filesystem>
#include <iostream>
#include <iomanip>
#include <limits>
#include <stdexcept>
#include <string_view>
#ifdef __linux__
#include <system_error>
#include <unistd.h>
#endif

namespace {
#ifdef __linux__
std::filesystem::path runtimePath(const std::filesystem::path& directory, const panai::cli::Command& tool) {
    const std::filesystem::path relative(tool.path);
    for (const auto& candidate : {directory / relative, directory / relative.filename()})
        if (std::filesystem::is_regular_file(candidate) && ::access(candidate.c_str(), X_OK) == 0)
            return candidate;
    return {};
}
#endif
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
        if (command == "mesh-boolean" && argc == 3) {
            try { return panai::cli::meshBoolean(engine, argv[2]); }
            catch (const std::exception&) { return 65; }
        }
#ifdef __linux__
        const auto directory = std::filesystem::canonical("/proc/self/exe").parent_path();
        if (command == "commands" && argc == 2) {
            std::cout << '[';
            bool first = true;
            for (const auto& tool : panai::cli::commands) {
                if (runtimePath(directory, tool).empty()) continue;
                if (!first) std::cout << ',';
                std::cout << '"' << tool.name << '"';
                first = false;
            }
            std::cout << "]\n";
            return 0;
        }
        for (const auto& tool : panai::cli::commands) {
            if (tool.name != command) continue;
            const auto executable = runtimePath(directory, tool);
            if (executable.empty()) throw std::runtime_error("Configured engine tool is missing");
            ::execv(executable.c_str(), argv + 1);
            throw std::system_error(errno, std::generic_category(), "Launch engine command");
        }
#endif
        if (command == "capabilities" && argc <= 2) {
            std::cout << "{\"engine\":\"" << panai::engineName << "\",\"version\":\"" << panai::engineVersion
                      << "\",\"meshBoolean\":\"" << name(engine.backendFor(bim::Job::meshBoolean))
                      << "\",\"sparseVolumeQuery\":\"" << name(engine.backendFor(bim::Job::sparseVolumeQuery))
                      << "\",\"cudaVisibleDevices\":" << engine.cudaDeviceCount() << "}\n";
            return 0;
        }
        if (command == "sample-nvdb-batch" && argc >= 3) {
            std::vector<int> devices;
            for (int i = 3; i < argc; ++i) devices.push_back(coordinate(argv[i]));
            std::vector<panai::Voxel> positions;
            std::string x, y, z;
            while (std::cin >> x) {
                if (!(std::cin >> y >> z) || positions.size() >= 1'000'000)
                    throw std::invalid_argument("Expected up to 1000000 XYZ triples on stdin");
                positions.push_back({coordinate(x), coordinate(y), coordinate(z)});
            }
            if (!std::cin.eof()) throw std::runtime_error("Could not read voxel coordinates");
            const auto result = engine.sampleNanoVdbBatch(argv[2], positions, devices);
            std::cout << "{\"backend\":\"cuda\",\"partitions\":[";
            for (std::size_t i = 0; i < result.devices.size(); ++i) {
                if (i) std::cout << ',';
                std::cout << "{\"cudaDevice\":" << result.devices[i] << ",\"samples\":" << result.samplesPerDevice[i] << '}';
            }
            std::cout << "],\"values\":[" << std::setprecision(std::numeric_limits<float>::max_digits10);
            for (std::size_t i = 0; i < result.values.size(); ++i) {
                if (i) std::cout << ',';
                std::cout << result.values[i];
            }
            std::cout << "]}\n";
            return 0;
        }
        if (command == "sample-nvdb" && (argc == 6 || argc == 7)) {
            const std::vector<panai::Voxel> position{{coordinate(argv[3]), coordinate(argv[4]), coordinate(argv[5])}};
            const int device = argc == 7 ? coordinate(argv[6]) : -1;
            if (argc == 7 && device < 0) throw std::invalid_argument("CUDA device must be non-negative");
            const auto samples = engine.sampleNanoVdb(argv[2], position, device);
            std::cout << "{\"backend\":\"cuda\",\"value\":" << samples.front();
            if (device >= 0) std::cout << ",\"cudaDevice\":" << device;
            std::cout << "}\n";
            return 0;
        }
        auto& help = command == "--help" ? std::cout : std::cerr;
        help << "Usage: panai-physical-world-engine capabilities | mesh-boolean {union|intersection|subtract} | "
                "sample-nvdb FILE X Y Z [CUDA_DEVICE] | "
                "sample-nvdb-batch FILE [CUDA_DEVICE ...] < coordinates.txt";
#ifdef __linux__
        help << " | commands | COMMAND [ARG ...]\nConfigured commands:";
        for (const auto& tool : panai::cli::commands) help << ' ' << tool.name;
#endif
        help << '\n';
        return command == "--help" ? 0 : 2;
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}

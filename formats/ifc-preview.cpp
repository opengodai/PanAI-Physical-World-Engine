#include <array>
#include <cerrno>
#include <cstdint>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <spawn.h>
#include <stdexcept>
#include <string>
#include <string_view>
#include <sys/wait.h>
#include <utility>

extern char** environ;
namespace fs = std::filesystem;

namespace {
class TemporaryDirectory {
public:
    explicit TemporaryDirectory(const fs::path& parent) {
        auto pattern = (parent / ".panai-ifc-XXXXXX").string();
        if (!mkdtemp(pattern.data()))
            throw std::runtime_error("Could not create IFC export workspace");
        path = pattern;
    }

    ~TemporaryDirectory() {
        std::error_code ignored;
        fs::remove_all(path, ignored);
    }

    fs::path path;
};

void convert(const fs::path& input, const fs::path& output, std::string kernel) {
    if (kernel != "opencascade" && kernel != "cgal")
        throw std::invalid_argument("Kernel must be opencascade or cgal");
    if (input.extension() != ".ifc" || !fs::is_regular_file(input) ||
        output.extension() != ".glb")
        throw std::invalid_argument("Expected an existing .ifc input and a new .glb output");

    const TemporaryDirectory scratch(output.parent_path());
    const auto preview = scratch.path / "preview.glb";
    const char* configured = std::getenv("PANAI_IFCCONVERT");
    const std::string executable = configured && *configured ? configured : PANAI_IFCCONVERT_EXECUTABLE;
    std::array<std::string, 9> args{
        executable, "-q", "--no-progress", "--kernel",
        std::move(kernel), "-j", "2", input.string(), preview.string()
    };
    std::array<char*, args.size() + 1> argv{};
    for (std::size_t i = 0; i < args.size(); ++i) argv[i] = args[i].data();

    pid_t child;
    if (posix_spawnp(&child, argv[0], nullptr, nullptr, argv.data(), environ) != 0)
        throw std::runtime_error("Could not start IfcConvert at " + executable);

    int status = 0;
    pid_t waited;
    do {
        waited = waitpid(child, &status, 0);
    } while (waited == -1 && errno == EINTR);
    if (waited != child || !WIFEXITED(status) || WEXITSTATUS(status) != 0)
        throw std::runtime_error("IfcConvert failed");

    std::array<unsigned char, 12> header{};
    std::ifstream stream(preview, std::ios::binary);
    if (!stream.read(reinterpret_cast<char*>(header.data()), header.size()) ||
        std::string_view(reinterpret_cast<const char*>(header.data()), 4) != "glTF" ||
        header[4] != 2 || header[5] || header[6] || header[7])
        throw std::runtime_error("IfcConvert did not produce GLB 2.0");
    const auto length = static_cast<std::uintmax_t>(header[8]) +
                        (static_cast<std::uintmax_t>(header[9]) << 8) +
                        (static_cast<std::uintmax_t>(header[10]) << 16) +
                        (static_cast<std::uintmax_t>(header[11]) << 24);
    if (length <= header.size() || fs::file_size(preview) != length)
        throw std::runtime_error("IfcConvert produced incomplete GLB output");

    // Publishing the validated file must not replace an existing output.
    fs::create_hard_link(preview, output);
}
}

int main(int argc, char** argv) {
    if (argc != 4) {
        std::cerr << "Usage: panai-ifc-preview {opencascade|cgal} INPUT.ifc OUTPUT.glb\n";
        return 64;
    }
    try {
        convert(fs::absolute(argv[2]), fs::absolute(argv[3]), argv[1]);
        return 0;
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 65;
    }
}

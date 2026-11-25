#pragma once

#include <cstdlib>
#include <filesystem>
#ifdef _WIN32
#include <random>
#endif
#include <stdexcept>

namespace panai {

// The staging file and its final name share a filesystem, so publication can
// create a new directory entry atomically without replacing an existing file.
class StagedFile {
public:
    explicit StagedFile(const std::filesystem::path& output)
        : destination_(std::filesystem::absolute(output)) {
#ifdef _WIN32
        std::random_device random;
        for (int i = 0; i < 32; ++i) {
            auto candidate = destination_.parent_path() / (".panai-output-" + std::to_string(random()));
            if (std::filesystem::create_directory(candidate)) {
                directory_ = candidate;
                return;
            }
        }
        throw std::runtime_error("Could not create a staging directory beside the output");
#else
        auto pattern = (destination_.parent_path() / ".panai-output-XXXXXX").string();
        if (!::mkdtemp(pattern.data()))
            throw std::runtime_error("Could not create a staging directory beside the output");
        directory_ = pattern;
#endif
    }
    StagedFile(const StagedFile&) = delete;
    StagedFile& operator=(const StagedFile&) = delete;
    ~StagedFile() {
        std::error_code ignored;
        std::filesystem::remove_all(directory_, ignored);
    }
    std::filesystem::path path() const { return directory_ / destination_.filename(); }
    void publish() const { std::filesystem::create_hard_link(path(), destination_); }

private:
    std::filesystem::path destination_;
    std::filesystem::path directory_;
};

}

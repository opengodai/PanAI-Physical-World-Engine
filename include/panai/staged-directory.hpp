#pragma once

#include <cerrno>
#include <cstdlib>
#include <filesystem>
#include <fcntl.h>
#include <linux/fs.h>
#include <sys/syscall.h>
#include <system_error>
#include <unistd.h>

namespace panai {
class StagedDirectory {
public:
    explicit StagedDirectory(const std::filesystem::path& output)
        : target_(std::filesystem::absolute(output)) {
        auto pattern = (target_.parent_path() / ".panai-job-XXXXXX").string();
        if (!::mkdtemp(pattern.data()))
            throw std::system_error(errno, std::generic_category(), "Stage job directory");
        staged_ = pattern;
    }
    StagedDirectory(const StagedDirectory&) = delete;
    ~StagedDirectory() {
        if (!staged_.empty()) {
            std::error_code ignored;
            std::filesystem::remove_all(staged_, ignored);
        }
    }
    std::filesystem::path file(std::string_view name) const { return staged_ / name; }
    void publish() {
        if (::syscall(SYS_renameat2, AT_FDCWD, staged_.c_str(), AT_FDCWD, target_.c_str(), RENAME_NOREPLACE) != 0)
            throw std::system_error(errno, std::generic_category(), "Publish new job directory");
        staged_.clear();
    }
private:
    std::filesystem::path target_, staged_;
};
}

#include <cerrno>
#include <cstdlib>
#include <filesystem>
#include <iostream>
#include <spawn.h>
#include <stdexcept>
#include <string>
#include <string_view>
#include <sys/wait.h>
#include <system_error>
#include <vector>

extern char** environ;
namespace fs = std::filesystem;

namespace {
bool repositoryOverride(std::string_view entry) {
    const auto key = entry.substr(0, entry.find('='));
    return key == "GIT_DIR" || key == "GIT_WORK_TREE" || key == "GIT_COMMON_DIR" ||
           key == "GIT_INDEX_FILE" || key == "GIT_OBJECT_DIRECTORY" ||
           key == "GIT_ALTERNATE_OBJECT_DIRECTORIES" || key == "GIT_NAMESPACE" ||
           key == "GIT_CONFIG" || key == "GIT_CONFIG_PARAMETERS" || key == "GIT_CONFIG_COUNT" ||
           key == "GIT_IMPLICIT_WORK_TREE" || key == "GIT_PREFIX" || key == "GIT_SHALLOW_FILE" ||
           key == "GIT_GRAFT_FILE" || key == "GIT_REPLACE_REF_BASE" || key == "GIT_NO_REPLACE_OBJECTS";
}

int runGit(std::vector<std::string> args) {
    std::vector<char*> argv;
    for (auto& arg : args) argv.push_back(arg.data());
    argv.push_back(nullptr);
    std::vector<char*> env;
    for (auto** value = environ; *value; ++value)
        if (!repositoryOverride(*value)) env.push_back(*value);
    env.push_back(nullptr);
    pid_t pid;
    const int error = posix_spawn(&pid, argv[0], nullptr, nullptr, argv.data(), env.data());
    if (error) throw std::system_error(error, std::generic_category(), "Start Git");
    int status = 0;
    pid_t waited;
    do { waited = waitpid(pid, &status, 0); } while (waited < 0 && errno == EINTR);
    if (waited != pid || !WIFEXITED(status)) throw std::runtime_error("Git did not exit normally");
    return WEXITSTATUS(status);
}

bool explicitBranch(std::string_view name) {
    // Switch accepts an existing local branch, never checkout's previous-branch shorthand.
    return !name.empty() && name.front() != '-' && name.front() != '@';
}

void appendPaths(std::vector<std::string>& command, int argc, char** argv) {
    command.emplace_back("--");
    for (int i = 3; i < argc; ++i) {
        const fs::path path(argv[i]);
        if (path.empty() || path.is_absolute())
            throw std::invalid_argument("Use repository-relative paths");
        for (const auto& item : path)
            if (item == "..") throw std::invalid_argument("Paths cannot leave the repository");
        command.emplace_back(argv[i]);
    }
}

int usage() {
    std::cerr << "Usage: panai-physical-world-engine vcs ACTION REPO [ARGS]\n"
                 "Actions: init, status, stage FILE..., unstage FILE..., diff [--staged],\n"
                 "         history, commit MESSAGE, branches, branch NAME, switch NAME\n";
    return 64;
}
}

int main(int argc, char** argv) {
    if (argc < 3) return usage();
    try {
        const std::string_view action(argv[1]);
        const auto root = fs::canonical(argv[2]);
        if (!fs::is_directory(root)) throw std::invalid_argument("Repository path must be a directory");
        const auto marker = root / ".git";
        const char* overrideTool = std::getenv("PANAI_GIT");
        if (overrideTool && *overrideTool && !fs::path(overrideTool).is_absolute())
            throw std::invalid_argument("PANAI_GIT must name an absolute executable path");
        std::vector<std::string> command{overrideTool && *overrideTool ? overrideTool : PANAI_GIT_EXECUTABLE,
                                         "--no-pager", "--literal-pathspecs",
                                         "-C", root.string()};
        if (action == "init" && argc == 3) {
            if (fs::symlink_status(marker).type() != fs::file_type::not_found)
                throw std::invalid_argument("Repository already exists at this location");
            command.insert(command.end(), {"init", "--initial-branch=main"});
            return runGit(std::move(command));
        }
        if (!fs::is_directory(marker) && !fs::is_regular_file(marker))
            throw std::invalid_argument("Specify the root of a Git working tree");
        command.push_back("--git-dir=" + marker.string());
        command.push_back("--work-tree=" + root.string());
        if (action == "status" && argc == 3) {
            command.insert(command.end(), {"status", "--porcelain=v1", "--branch"});
        } else if ((action == "stage" || action == "unstage") && argc > 3) {
            if (action == "stage") command.emplace_back("add");
            else command.insert(command.end(), {"reset", "--quiet"});
            appendPaths(command, argc, argv);
        } else if (action == "diff" && (argc == 3 || (argc == 4 && std::string_view(argv[3]) == "--staged"))) {
            command.insert(command.end(), {"diff", "--no-ext-diff", "--no-textconv"});
            if (argc == 4) command.emplace_back("--cached");
        } else if (action == "history" && argc == 3) {
            command.insert(command.end(), {"log", "--format=%H %s"});
        } else if (action == "commit" && argc == 4) {
            command.insert(command.end(), {"commit", "--message", argv[3]});
        } else if (action == "branches" && argc == 3) {
            command.insert(command.end(), {"branch", "--list"});
        } else if ((action == "branch" || action == "switch") && argc == 4 && explicitBranch(argv[3])) {
            if (action == "branch") command.emplace_back("branch");
            else command.insert(command.end(), {"switch", "--no-guess", "--no-recurse-submodules"});
            command.insert(command.end(), {"--", argv[3]});
        } else {
            return usage();
        }
        return runGit(std::move(command));
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 65;
    }
}

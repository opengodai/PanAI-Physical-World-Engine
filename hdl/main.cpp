#include <cerrno>
#include <filesystem>
#include <fcntl.h>
#include <fstream>
#include <iostream>
#include <spawn.h>
#include <stdexcept>
#include <string>
#include <string_view>
#include <system_error>
#include <sys/wait.h>
#include <unistd.h>
#include <vector>

namespace fs = std::filesystem;
extern char** environ;

namespace {
int launch(std::vector<std::string> args, const fs::path& work, const char* log) {
    std::vector<char*> argv;
    for (auto& arg : args) argv.push_back(arg.data());
    argv.push_back(nullptr);
    posix_spawn_file_actions_t actions;
    int error = posix_spawn_file_actions_init(&actions);
    if (error) throw std::system_error(error, std::generic_category(), "Initialize HDL process");
    error = posix_spawn_file_actions_addchdir_np(&actions, work.c_str());
    if (!error) error = posix_spawn_file_actions_addopen(&actions, STDOUT_FILENO, log,
                                                       O_WRONLY | O_CREAT | O_EXCL, 0600);
    if (!error) error = posix_spawn_file_actions_adddup2(&actions, STDOUT_FILENO, STDERR_FILENO);
    pid_t pid;
    if (!error) error = posix_spawn(&pid, argv[0], &actions, nullptr, argv.data(), environ);
    posix_spawn_file_actions_destroy(&actions);
    if (error) throw std::system_error(error, std::generic_category(), "Start HDL process");
    int status = 0;
    pid_t waited;
    do { waited = waitpid(pid, &status, 0); } while (waited < 0 && errno == EINTR);
    if (waited != pid) throw std::system_error(errno, std::generic_category(), "Wait for HDL process");
    if (WIFEXITED(status)) return WEXITSTATUS(status);
    if (WIFSIGNALED(status)) return 128 + WTERMSIG(status);
    throw std::runtime_error("Unexpected HDL process status");
}

bool validTop(std::string_view top) {
    const std::string_view letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz_";
    const std::string_view identifier = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz_0123456789$";
    return !top.empty() && letters.find(top.front()) != std::string_view::npos &&
           top.find_first_not_of(identifier) == std::string_view::npos;
}

int report(const fs::path& work, std::string_view backend, int compile, int simulation) {
    const auto result = "{\"backend\":\"" + std::string(backend) + "\",\"compileExit\":" +
                        std::to_string(compile) + ",\"simulationExit\":" +
                        (simulation == -1 ? "null" : std::to_string(simulation)) + "}\n";
    std::ofstream file(work / "result.json");
    file.exceptions(std::ios::failbit | std::ios::badbit);
    file << result;
    file.close();
    std::cout << result;
    return compile ? compile : simulation;
}
}

int main(int argc, char** argv) {
    const std::string_view backend = argc > 1 ? argv[1] : "";
    if (argc < 6 || (backend != "synopsys-vcs" && backend != "verilator")) {
        std::cerr << "Usage: panai-physical-world-engine hdl {synopsys-vcs|verilator} TOOL TOP NEW_RUN_DIR SOURCE...\n";
        return 64;
    }
    try {
        const auto tool = fs::canonical(argv[2]);
        const std::string top(argv[3]);
        if (!fs::is_regular_file(tool) || access(tool.c_str(), X_OK) != 0 || !validTop(top))
            throw std::invalid_argument("Expected an executable simulator and an HDL top module name");
        const bool vcs = backend == "synopsys-vcs";
        const auto requested = fs::absolute(argv[4]);
        const auto work = fs::canonical(requested.parent_path()) / requested.filename();
        if (!vcs && work.string().find_first_of(" \t\r\n") != std::string::npos)
            throw std::invalid_argument("Verilator's Make build requires a run path without whitespace");
        const auto simulator = work / (vcs ? "simv" : "obj_dir/simv");
        std::vector<std::string> compile{tool.string()};
        if (vcs) compile.insert(compile.end(), {"-full64", "-sverilog", "-top", top, "-o", "simv"});
        else compile.insert(compile.end(), {"--binary", "--timing", "--top-module", top, "-o", "simv"});
        for (int i = 5; i < argc; ++i) {
            const auto source = fs::canonical(argv[i]);
            if (!fs::is_regular_file(source) ||
                (source.extension() != ".v" && source.extension() != ".sv"))
                throw std::invalid_argument("Expected local .v or .sv sources");
            compile.push_back(source.string());
        }
        if (!fs::create_directory(work)) throw std::invalid_argument("Run directory already exists");
        const int compiled = launch(std::move(compile), work, "compile.log");
        if (compiled) return report(work, backend, compiled, -1);
        if (!fs::is_regular_file(simulator) || access(simulator.c_str(), X_OK) != 0)
            throw std::runtime_error("Compiler exited successfully without an executable simulator");
        const int simulated = launch({simulator.string()}, work, "simulation.log");
        return report(work, backend, compiled, simulated);
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 65;
    }
}

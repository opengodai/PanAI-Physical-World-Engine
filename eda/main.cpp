#include <panai/staged-file.hpp>
#include <cerrno>
#include <cstdlib>
#include <iostream>
#include <spawn.h>
#include <string>
#include <string_view>
#include <sys/wait.h>
#include <system_error>
#include <unistd.h>
#include <vector>

extern char** environ;
namespace fs = std::filesystem;

namespace {
int run(std::vector<std::string> args) {
    std::vector<char*> argv;
    for (auto& arg : args) argv.push_back(arg.data());
    argv.push_back(nullptr);
    posix_spawn_file_actions_t fileActions;
    int error = posix_spawn_file_actions_init(&fileActions);
    if (error) throw std::system_error(error, std::generic_category(), "Initialize KiCad process");
    error = posix_spawn_file_actions_adddup2(&fileActions, STDERR_FILENO, STDOUT_FILENO);
    pid_t pid;
    if (!error) error = posix_spawnp(&pid, argv[0], &fileActions, nullptr, argv.data(), environ);
    posix_spawn_file_actions_destroy(&fileActions);
    if (error) throw std::system_error(error, std::generic_category(), "Start KiCad");
    int status = 0;
    pid_t waited;
    do { waited = waitpid(pid, &status, 0); } while (waited == -1 && errno == EINTR);
    if (waited != pid || !WIFEXITED(status)) throw std::runtime_error("KiCad did not exit normally");
    return WEXITSTATUS(status);
}
}

int main(int argc, char** argv) {
    try {
        const std::string_view action = argc > 1 ? argv[1] : "";
        if (argc != 4 || (action != "pcb-drc" && action != "pcb-step" &&
                          action != "sch-erc" && action != "sch-bom" && action != "sch-netlist")) {
            std::cerr << "Usage: panai-eda {pcb-drc|pcb-step|sch-erc|sch-bom|sch-netlist} INPUT OUTPUT\n";
            return 64;
        }
        const bool pcb = action.substr(0, 3) == "pcb";
        const bool rules = action == "pcb-drc" || action == "sch-erc";
        const fs::path input = fs::absolute(argv[2]), output = fs::absolute(argv[3]);
        const auto expected = rules ? ".json" : action == "pcb-step" ? ".step" :
                              action == "sch-bom" ? ".csv" : ".xml";
        if (!fs::is_regular_file(input) || input.extension() != (pcb ? ".kicad_pcb" : ".kicad_sch") ||
            output.extension() != expected)
            throw std::invalid_argument("Input or output extension does not match the requested EDA operation");
        panai::StagedFile staged(output);
        const char* overrideTool = std::getenv("PANAI_KICAD_CLI");
        std::vector<std::string> args{overrideTool && *overrideTool ? overrideTool : PANAI_KICAD_CLI, pcb ? "pcb" : "sch"};
        if (rules) {
            args.insert(args.end(), {pcb ? "drc" : "erc", "--format", "json", "--exit-code-violations"});
        } else if (action == "pcb-step") {
            args.insert(args.end(), {"export", "step", "--board-only"});
        } else if (action == "sch-bom") {
            args.insert(args.end(), {"export", "bom", "--fields", "Reference,Value,Footprint,${QUANTITY}",
                                     "--labels", "Reference,Value,Footprint,Quantity"});
        } else {
            args.insert(args.end(), {"export", "netlist", "--format", "kicadxml"});
        }
        args.insert(args.end(), {"--output", staged.path().string(), input.string()});
        const int status = run(std::move(args));
        if (status != 0 && !(rules && status == 5))
            throw std::runtime_error("KiCad operation failed with exit code " + std::to_string(status));
        if (!fs::is_regular_file(staged.path()) || fs::file_size(staged.path()) == 0)
            throw std::runtime_error("KiCad generated no result");
        staged.publish();
        std::cout << "{\"tool\":\"KiCad\",\"operation\":\"" << action << "\",\"ruleViolations\":"
                  << (status == 5 ? "true" : "false") << "}\n";
        return status;
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 65;
    }
}

#pragma once
#include <filesystem>
#include <vector>

namespace panai {
void assembleUsd(const std::filesystem::path& output,
                 const std::vector<std::filesystem::path>& assets);
}

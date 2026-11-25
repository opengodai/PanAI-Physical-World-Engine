#pragma once

#include <filesystem>
#include <optional>
#include <string>
#include <vector>

namespace panai::ifc {
std::string newColumn(const std::filesystem::path& destination, const std::string& name,
                      double widthMm, double depthMm, double heightMm);
struct TextEdit {
    std::string globalId;
    std::string attribute;
    std::optional<std::string> value;
};
std::optional<std::string> getText(const std::filesystem::path& source,
                                   const std::string& globalId, const std::string& attribute);
void editText(const std::filesystem::path& source, const std::filesystem::path& output,
              const std::vector<TextEdit>& edits);
}

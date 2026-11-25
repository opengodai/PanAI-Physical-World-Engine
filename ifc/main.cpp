#include "document.hpp"
#include <iostream>
#include <stdexcept>
#include <string_view>

namespace {
double dimension(const std::string& text) {
    std::size_t end;
    const double result = std::stod(text, &end);
    if (end != text.size()) throw std::invalid_argument("Invalid IFC dimension");
    return result;
}
}

int main(int argc, char** argv) {
    try {
        const std::string_view command = argc > 1 ? argv[1] : "";
        if (command == "new-column" && argc == 7) {
            std::cout << panai::ifc::newColumn(argv[2], argv[3], dimension(argv[4]),
                                               dimension(argv[5]), dimension(argv[6])) << '\n';
        } else if (command == "get" && argc == 5) {
            const auto value = panai::ifc::getText(argv[2], argv[3], argv[4]);
            if (!value) return 3;
            std::cout << *value << '\n';
        } else if (command == "edit" && argc >= 7) {
            std::vector<panai::ifc::TextEdit> edits;
            for (int i = 4; i < argc;) {
                const std::string_view action = argv[i++];
                if (i + 1 >= argc) throw std::invalid_argument("Missing IFC GlobalId or attribute");
                panai::ifc::TextEdit edit{argv[i], argv[i + 1], std::nullopt};
                i += 2;
                if (action == "set" && i < argc) edit.value = argv[i++];
                else if (action != "clear") throw std::invalid_argument("Expected set ID FIELD VALUE or clear ID FIELD");
                edits.push_back(std::move(edit));
            }
            panai::ifc::editText(argv[2], argv[3], edits);
        } else {
            std::cerr << "Usage: panai-ifc new-column OUTPUT NAME WIDTH_MM DEPTH_MM HEIGHT_MM | get INPUT ID FIELD | edit INPUT OUTPUT "
                         "{set ID FIELD VALUE|clear ID FIELD} ...\n";
            return 64;
        }
        return 0;
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 65;
    }
}

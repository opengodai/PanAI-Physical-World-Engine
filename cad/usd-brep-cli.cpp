#include "exact.hpp"
#include "usd-brep.hpp"
#include <Standard_Failure.hxx>
#include <iostream>
#include <string_view>

int main(int argc, char** argv) {
    try {
        if (argc == 4 && std::string_view(argv[1]) == "export") {
            panai::cad::writeUsdBrep(panai::cad::readShape(argv[2]), argv[3]);
        } else if (argc == 4 && std::string_view(argv[1]) == "import") {
            panai::cad::writeShape(panai::cad::readUsdBrep(argv[2]), argv[3]);
        } else {
            std::cerr << "Usage: panai-usd-brep export CAD_FILE USD_FILE | import USD_FILE CAD_FILE\n";
            return 64;
        }
        return 0;
    } catch (const Standard_Failure& e) { std::cerr << e.GetMessageString() << '\n'; }
    catch (const std::exception& e) { std::cerr << e.what() << '\n'; }
    return 65;
}

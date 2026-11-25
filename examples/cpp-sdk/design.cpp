#include <panai/ifc/document.hpp>
#include <panai/cad/exact.hpp>
#include <panai/cad/usd-brep.hpp>
#include <panai/usd/usd-assembly.hpp>
#include <iostream>

int main(int argc, char** argv) {
    if (argc != 3) {
        std::cerr << "Usage: design-sample INPUT.step NEW_DIRECTORY\n";
        return 64;
    }
    try {
        const std::filesystem::path directory(argv[2]);
        if (!std::filesystem::create_directory(directory)) throw std::runtime_error("Output directory already exists");
        const auto source = panai::cad::readShape(argv[1]);
        const auto part = directory / "part.usdc";
        const auto scene = directory / "assembly.usda";
        panai::cad::writeUsdBrep(source, part);
        panai::assembleUsd(scene, {part});
        const auto geometry = panai::cad::measure(panai::cad::readUsdBrep(scene));
        const auto model = directory / "column.ifc";
        const auto id = panai::ifc::newColumn(model, "C1", 200, 300, 3000);
        if (panai::ifc::getText(model, id, "Name") != "C1") return 1;
        std::cout << "Solids: " << geometry.solids << ", volume in mm^3: " << geometry.solidVolume << '\n';
        return 0;
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 65;
    }
}

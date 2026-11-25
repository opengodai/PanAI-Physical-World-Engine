#include "exact.hpp"
#include <BRepBndLib.hxx>
#include <BRepPrimAPI_MakeBox.hxx>
#include <Bnd_Box.hxx>
#include <Standard_Failure.hxx>
#include <algorithm>
#include <cmath>
#include <iomanip>
#include <iostream>
#include <stdexcept>
#include <string_view>

namespace cad = panai::cad;

namespace {
double number(const std::string& input) {
    std::size_t end = 0;
    const double value = std::stod(input, &end);
    if (end != input.size() || !std::isfinite(value))
        throw std::invalid_argument("Expected a finite dimension in millimeters");
    return value;
}
}

int main(int argc, char** argv) {
    if (argc != 7 || std::string_view(argv[1]) != "mold-half") {
        std::cerr << "Usage: panai-physical-world-engine casting mold-half PART SPLIT_Z_MM MARGIN_MM lower|upper OUTPUT\n";
        return 64;
    }
    try {
        const double split = number(argv[3]);
        const double margin = number(argv[4]);
        const std::string_view half(argv[5]);
        if (margin <= 0 || (half != "lower" && half != "upper"))
            throw std::invalid_argument("Expected a positive margin and lower or upper half");
        const auto part = cad::readShape(argv[2]);
        const auto input = cad::measure(part);
        if (input.solids != 1 || input.solidVolume <= 0)
            throw std::invalid_argument("Expected one valid casting solid");
        Bnd_Box bounds;
        BRepBndLib::AddOptimal(part, bounds, false, false);
        if (bounds.IsVoid() || bounds.IsOpen()) throw std::invalid_argument("Casting needs finite bounds");
        double x0, y0, z0, x1, y1, z1;
        bounds.Get(x0, y0, z0, x1, y1, z1);
        if (!(z0 < split && split < z1))
            throw std::invalid_argument("The split plane must be inside the casting Z bounds");
        const gp_Pnt low(x0 - margin, y0 - margin, half == "lower" ? z0 - margin : split);
        const gp_Pnt high(x1 + margin, y1 + margin, half == "lower" ? split : z1 + margin);
        for (double value : {low.X(), low.Y(), low.Z(), high.X(), high.Y(), high.Z()})
            if (!std::isfinite(value)) throw std::invalid_argument("Mold stock bounds overflow");
        const auto stock = BRepPrimAPI_MakeBox(low, high).Shape();
        const auto cavity = cad::measure(cad::booleanShape(cad::Operation::intersect, stock, part));
        const auto mold = cad::booleanShape(cad::Operation::subtract, stock, part);
        const auto measured = cad::measure(mold);
        const double stockVolume = cad::measure(stock).solidVolume;
        if (measured.solids != 1 || cavity.solidVolume <= 0.0 ||
            std::abs(measured.solidVolume + cavity.solidVolume - stockVolume) >
                std::max(1e-6, stockVolume * 1e-7))
            throw std::runtime_error("Mold half failed the solid and volume checks");
        cad::writeShape(mold, argv[6]);
        std::cout << std::setprecision(17) << "{\"half\":\"" << half << "\",\"splitZMm\":" << split
                  << ",\"stockVolumeMm3\":" << stockVolume << ",\"cavityVolumeMm3\":" << cavity.solidVolume
                  << ",\"moldVolumeMm3\":" << measured.solidVolume << "}\n";
        return 0;
    } catch (const Standard_Failure& error) {
        std::cerr << error.GetMessageString() << '\n';
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
    }
    return 65;
}

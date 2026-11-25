#include "exact.hpp"
#include <BRepPrimAPI_MakeBox.hxx>
#include <BRepPrimAPI_MakeCylinder.hxx>
#include <BRepPrimAPI_MakeSphere.hxx>
#include <Standard_Failure.hxx>
#include <cmath>
#include <iomanip>
#include <iostream>
#include <stdexcept>
#include <string_view>

namespace cad = panai::cad;

namespace {
double length(const std::string& s) {
    std::size_t consumed = 0;
    const double v = std::stod(s, &consumed);
    if (consumed != s.size() || !std::isfinite(v) || v <= 0.)
        throw std::invalid_argument("Length must be finite and positive");
    return v;
}
}

int main(int argc, char** argv) {
    try {
        const std::string_view command = argc > 1 ? argv[1] : "";
        if (command == "box" && argc == 6) {
            cad::writeShape(BRepPrimAPI_MakeBox(length(argv[2]), length(argv[3]), length(argv[4])).Shape(), argv[5]);
        } else if (command == "cylinder" && argc == 5) {
            cad::writeShape(BRepPrimAPI_MakeCylinder(length(argv[2]), length(argv[3])).Shape(), argv[4]);
        } else if (command == "sphere" && argc == 4) {
            cad::writeShape(BRepPrimAPI_MakeSphere(length(argv[2])).Shape(), argv[3]);
        } else if (command == "inspect" && argc == 3) {
            const auto m = cad::measure(cad::readShape(argv[2]));
            std::cout << std::setprecision(17) << "{\"solids\":" << m.solids << ",\"faces\":" << m.faces
                      << ",\"cylindricalFaces\":" << m.cylindricalFaces << ",\"sphericalFaces\":"
                      << m.sphericalFaces << ",\"solidVolumeMm3\":" << m.solidVolume
                      << ",\"surfaceAreaMm2\":" << m.surfaceArea << "}\n";
        } else if (command == "convert" && argc == 4) {
            cad::writeShape(cad::readShape(argv[2]), argv[3]);
        } else if ((command == "union" || command == "intersection" || command == "subtract") && argc == 5) {
            const auto operation = command == "union" ? cad::Operation::unite :
                                   command == "intersection" ? cad::Operation::intersect : cad::Operation::subtract;
            const auto result = cad::booleanShape(operation, cad::readShape(argv[2]), cad::readShape(argv[3]));
            cad::writeShape(result, argv[4]);
        } else {
            std::cerr << "Usage: panai-cad box X Y Z OUT | cylinder R H OUT | sphere R OUT | inspect FILE | convert INPUT OUTPUT | "
                         "{union|intersection|subtract} A B OUTPUT\n";
            return 64;
        }
        return 0;
    } catch (const Standard_Failure& error) {
        std::cerr << error.GetMessageString() << '\n';
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
    }
    return 65;
}

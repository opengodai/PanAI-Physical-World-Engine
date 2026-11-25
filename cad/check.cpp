#include "exact.hpp"
#include <BRepPrimAPI_MakeBox.hxx>
#include <BRepPrimAPI_MakeCylinder.hxx>
#include <BRepPrimAPI_MakeSphere.hxx>
#include <Standard_Failure.hxx>
#include <cmath>
#include <iostream>
#include <stdexcept>

namespace cad = panai::cad;
namespace fs = std::filesystem;
int main() {
    try {
        const auto box = BRepPrimAPI_MakeBox(20., 20., 10.).Shape();
        const gp_Ax2 axis(gp_Pnt(10, 10, -2), gp_Dir(0, 0, 1));
        const auto cylinder = BRepPrimAPI_MakeCylinder(axis, 3., 14.).Shape();
        const auto sphere = BRepPrimAPI_MakeSphere(4.).Shape();
        const auto cut = cad::booleanShape(cad::Operation::subtract, box, cylinder);
        const auto common = cad::booleanShape(cad::Operation::intersect, box, cylinder);
        const auto united = cad::booleanShape(cad::Operation::unite, box, cylinder);
        const double pi = std::acos(-1.);
        if (std::abs(cad::measure(common).solidVolume - 90*pi) > 1e-6 ||
            std::abs(cad::measure(united).solidVolume - (4000+36*pi)) > 1e-6)
            throw std::runtime_error("Unexpected exact intersection or union volume");

        for (const auto* name : {"cut.brep", "cut.step", "cut.iges"}) {
            fs::remove(name);
            cad::writeShape(cut, name);
            const auto result = cad::measure(cad::readShape(name));
            if (result.solids != 1 || result.cylindricalFaces != 1 ||
                std::abs(result.solidVolume - (4000-90*pi)) > 1e-5)
                throw std::runtime_error(std::string("Drilled shape changed in ") + name);
            bool refused = false;
            try { cad::writeShape(sphere, name); } catch (const fs::filesystem_error&) { refused = true; }
            if (!refused || cad::measure(cad::readShape(name)).cylindricalFaces != 1)
                throw std::runtime_error("Existing CAD revision was replaced");
        }
        fs::remove("sphere.step");
        cad::writeShape(sphere, "sphere.step");
        if (cad::measure(cad::readShape("sphere.step")).sphericalFaces != 1)
            throw std::runtime_error("Sphere lost analytical surface");
        return 0;
    } catch (const Standard_Failure& error) { std::cerr << error.GetMessageString() << '\n'; }
    catch (const std::exception& error) { std::cerr << error.what() << '\n'; }
    return 1;
}

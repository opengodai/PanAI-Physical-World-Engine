#include "exact.hpp"
#include "usd-brep.hpp"
#include <BRepBuilderAPI_MakeEdge.hxx>
#include <BRepBuilderAPI_MakeFace.hxx>
#include <BRepBuilderAPI_MakePolygon.hxx>
#include <BRepBuilderAPI_MakeWire.hxx>
#include <BRepPrimAPI_MakeBox.hxx>
#include <BRepPrimAPI_MakeCylinder.hxx>
#include <BRepPrimAPI_MakeSphere.hxx>
#include <BRepGProp.hxx>
#include <GProp_GProps.hxx>
#include <Standard_Failure.hxx>
#include <gp_Circ.hxx>
#include <TopoDS.hxx>
#include <iostream>
#include <cmath>
#include <fstream>

namespace cad = panai::cad;
namespace fs = std::filesystem;

int main() {
    try {
        BRepBuilderAPI_MakePolygon rectangle;
        for (const gp_Pnt& p : {gp_Pnt(-3,-2,0), gp_Pnt(3,-2,0), gp_Pnt(3,2,0), gp_Pnt(-3,2,0)})
            rectangle.Add(p);
        rectangle.Close();
        const gp_Ax2 axis(gp_Pnt(0,0,0), gp_Dir(0,0,1));
        auto hole = BRepBuilderAPI_MakeWire(BRepBuilderAPI_MakeEdge(gp_Circ(axis, 1.)).Edge()).Wire();
        hole.Reverse();
        BRepBuilderAPI_MakeFace plate(rectangle.Wire(), true);
        plate.Add(hole);
        const auto sphere = BRepPrimAPI_MakeSphere(2.).Shape();
        const auto cylinder = BRepPrimAPI_MakeCylinder(1.5, 4.).Shape();
        const auto box = BRepPrimAPI_MakeBox(2., 3., 4.).Shape();
        const auto stock = BRepPrimAPI_MakeBox(20.,20.,10.).Shape();
        const gp_Ax2 bore(gp_Pnt(10.,10.,-2.), gp_Dir(0.,0.,1.));
        const auto tool = BRepPrimAPI_MakeCylinder(bore,3.,14.).Shape();
        fs::remove("bore-input.step");
        cad::writeShape(cad::booleanShape(cad::Operation::subtract, stock, tool), "bore-input.step");
        const auto bored = cad::readShape("bore-input.step");
        for (auto pair : {std::make_pair("box",box), std::make_pair("cylinder", cylinder),
                          std::make_pair("sphere", sphere), std::make_pair("perforated-face", plate.Shape()),
                          std::make_pair("bored-solid", bored)}) {
            fs::path output = fs::path(pair.first).replace_extension(".usdc");
            fs::remove(output);
            cad::writeUsdBrep(pair.second, output);
            const auto reopened = cad::readUsdBrep(output);
            if ((cad::measure(reopened).faces != cad::measure(pair.second).faces))
                throw std::runtime_error("USD-BREP face count mismatch");
            std::cout << pair.first << " validated\n";
        }
        std::ofstream placement("placed-cylinder.usda");
        placement << R"USD(#usda 1.0
(
    metersPerUnit = 1
    upAxis = "Y"
)
def Xform "Assembly" {
    double3 xformOp:translate = (1, 2, 3)
    double3 xformOp:scale = (0.002, 0.002, 0.002)
    uniform token[] xformOpOrder = ["xformOp:translate", "xformOp:scale"]
    def "Cylinder" (prepend references = @./cylinder.usdc@) {}
}
)USD";
        placement.close();
        const auto transformed = cad::readUsdBrep("placed-cylinder.usda");
        GProp_GProps properties;
        BRepGProp::VolumeProperties(transformed, properties);
        if (properties.CentreOfMass().Distance(gp_Pnt(1000., -3004., 2000.)) > 1e-5 ||
            std::abs(properties.Mass() - 72. * std::acos(-1.)) > 1e-5 ||
            cad::measure(transformed).cylindricalFaces != 1)
            throw std::runtime_error("USD placement, analytical cylinder or unit conversion changed");
        return 0;
    } catch (const Standard_Failure& e) { std::cerr << e.GetMessageString() << '\n'; }
    catch (const std::exception& e) { std::cerr << e.what() << '\n'; }
    return 1;
}

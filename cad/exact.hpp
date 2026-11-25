#pragma once

#include <TopoDS_Shape.hxx>
#include <filesystem>

namespace panai::cad {
enum class Operation { unite, intersect, subtract };

struct Measurements {
    int solids;
    int faces;
    int cylindricalFaces;
    int sphericalFaces;
    double solidVolume;
    double surfaceArea;
};

TopoDS_Shape readShape(const std::filesystem::path& source);
Measurements measure(const TopoDS_Shape& shape);
TopoDS_Shape booleanShape(Operation operation, const TopoDS_Shape& a, const TopoDS_Shape& b);
void writeShape(const TopoDS_Shape& shape, const std::filesystem::path& destination);
}

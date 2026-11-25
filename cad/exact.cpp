#include "exact.hpp"
#include <panai/staged-file.hpp>
#include <BRepAdaptor_Surface.hxx>
#include <BRepAlgoAPI_BooleanOperation.hxx>
#include <BRepCheck_Analyzer.hxx>
#include <BRepGProp.hxx>
#include <BRepTools.hxx>
#include <BRep_Builder.hxx>
#include <GProp_GProps.hxx>
#include <IGESControl_Reader.hxx>
#include <IGESControl_Writer.hxx>
#include <NCollection_IndexedMap.hxx>
#include <NCollection_List.hxx>
#include <STEPControl_Reader.hxx>
#include <STEPControl_Writer.hxx>
#include <TopExp.hxx>
#include <TopoDS.hxx>
#include <algorithm>
#include <cctype>
#include <cmath>
#include <stdexcept>

namespace fs = std::filesystem;

namespace panai::cad {
namespace {
enum class Format { brep, step, iges };

Format format(const fs::path& path) {
    auto ext = path.extension().string();
    std::transform(ext.begin(), ext.end(), ext.begin(),
                   [](unsigned char c) { return static_cast<char>(std::tolower(c)); });
    if (ext == ".brep" || ext == ".brp") return Format::brep;
    if (ext == ".step" || ext == ".stp") return Format::step;
    if (ext == ".iges" || ext == ".igs") return Format::iges;
    throw std::invalid_argument("Expected BREP, STEP or IGES");
}

void checkShape(const TopoDS_Shape& shape) {
    if (shape.IsNull() || !BRepCheck_Analyzer(shape).IsValid())
        throw std::runtime_error("Invalid BRep topology or geometry");
}

void checkEquivalent(const Measurements& a, const Measurements& b) {
    if (a.solids != b.solids || (a.faces > 0 && b.faces == 0) ||
        std::abs(a.solidVolume - b.solidVolume) > std::max(1e-6, std::abs(a.solidVolume) * 1e-6) ||
        std::abs(a.surfaceArea - b.surfaceArea) > std::max(1e-6, std::abs(a.surfaceArea) * 1e-6))
        throw std::runtime_error("Exported CAD file failed solid count, surface area or volume readback");
}
}

TopoDS_Shape readShape(const fs::path& path) {
    if (!fs::is_regular_file(path)) throw std::invalid_argument("Expected a local CAD file");
    TopoDS_Shape shape;
    switch (format(path)) {
    case Format::brep: {
        BRep_Builder builder;
        if (!BRepTools::Read(shape, path.c_str(), builder))
            throw std::runtime_error("BREP read failed");
        break;
    }
    case Format::step: {
        STEPControl_Reader reader;
        if (reader.ReadFile(path.c_str()) != IFSelect_RetDone) throw std::runtime_error("STEP read failed");
        reader.SetSystemLengthUnit(1.);
        if (!reader.TransferRoots()) throw std::runtime_error("STEP contains no transferable roots");
        shape = reader.OneShape();
        break;
    }
    case Format::iges: {
        IGESControl_Reader reader;
        if (reader.ReadFile(path.c_str()) != IFSelect_RetDone || !reader.TransferRoots())
            throw std::runtime_error("IGES read or transfer failed");
        shape = reader.OneShape();
        break;
    }
    }
    checkShape(shape);
    return shape;
}

Measurements measure(const TopoDS_Shape& shape) {
    checkShape(shape);
    NCollection_IndexedMap<TopoDS_Shape, TopTools_ShapeMapHasher> solids, faces;
    TopExp::MapShapes(shape, TopAbs_SOLID, solids);
    TopExp::MapShapes(shape, TopAbs_FACE, faces);
    GProp_GProps area;
    BRepGProp::SurfaceProperties(shape, area);
    Measurements result{solids.Extent(), faces.Extent(), 0, 0, 0.0, area.Mass()};
    for (const auto& solid : solids) {
        GProp_GProps properties;
        BRepGProp::VolumeProperties(solid, properties);
        result.solidVolume += std::abs(properties.Mass());
    }
    if (!std::isfinite(result.solidVolume) || !std::isfinite(result.surfaceArea))
        throw std::runtime_error("Non-finite CAD geometry measure");
    for (const auto& face : faces) {
        const auto surface = BRepAdaptor_Surface(TopoDS::Face(face)).GetType();
        result.cylindricalFaces += surface == GeomAbs_Cylinder;
        result.sphericalFaces += surface == GeomAbs_Sphere;
    }
    return result;
}

TopoDS_Shape booleanShape(Operation operation, const TopoDS_Shape& a, const TopoDS_Shape& b) {
    checkShape(a);
    checkShape(b);
    NCollection_List<TopoDS_Shape> arguments, tools;
    arguments.Append(a);
    tools.Append(b);
    BRepAlgoAPI_BooleanOperation algorithm;
    algorithm.SetArguments(arguments);
    algorithm.SetTools(tools);
    algorithm.SetNonDestructive(true);
    switch (operation) {
    case Operation::unite: algorithm.SetOperation(BOPAlgo_FUSE); break;
    case Operation::intersect: algorithm.SetOperation(BOPAlgo_COMMON); break;
    case Operation::subtract: algorithm.SetOperation(BOPAlgo_CUT); break;
    }
    algorithm.Build();
    if (!algorithm.IsDone() || algorithm.HasErrors()) throw std::runtime_error("OCCT Boolean failed");
    const auto result = algorithm.Shape();
    checkShape(result);
    return result;
}

void writeShape(const TopoDS_Shape& shape, const fs::path& destination) {
    const auto expected = measure(shape);
    const auto target = format(destination);
    StagedFile staged(destination);
    const auto file = staged.path();
    switch (target) {
    case Format::brep:
        if (!BRepTools::Write(shape, file.c_str())) throw std::runtime_error("BREP write failed");
        break;
    case Format::step: {
        STEPControl_Writer writer;
        if (writer.Transfer(shape, STEPControl_AsIs) != IFSelect_RetDone ||
            writer.Write(file.c_str()) != IFSelect_RetDone) throw std::runtime_error("STEP write failed");
        break;
    }
    case Format::iges: {
        IGESControl_Writer writer("MM", 1);
        if (!writer.AddShape(shape) || !writer.Write(file.c_str()))
            throw std::runtime_error("IGES write failed");
        break;
    }
    }
    checkEquivalent(expected, measure(readShape(file)));
    staged.publish();
}
}

// OpenUSD declares Handle methods; include its headers before OCCT's Handle macro.
#include <OcctExport.h>
#include <OcctFileConverter.h>
#include <UsdBrepStageUtils.h>
#include <UsdBrepUtilities.h>
#include <pxr/usd/usd/primRange.h>
#include <pxr/usd/usdGeom/metrics.h>
#include <pxr/usd/usdGeom/xform.h>
#include <pxr/usd/usdGeom/xformCache.h>
#include "usd-brep.hpp"
#include "exact.hpp"
#include <panai/staged-file.hpp>
#include <BRepBndLib.hxx>
#include <BRepBuilderAPI_GTransform.hxx>
#include <BRepBuilderAPI_Transform.hxx>
#include <BRepCheck_Analyzer.hxx>
#include <BRepGProp.hxx>
#include <BRepLib.hxx>
#include <BRepTools.hxx>
#include <BRep_Builder.hxx>
#include <BRep_Tool.hxx>
#include <Bnd_Box.hxx>
#include <GProp_GProps.hxx>
#include <Precision.hxx>
#include <ShapeFix_Shape.hxx>
#include <TopExp.hxx>
#include <TopExp_Explorer.hxx>
#include <TopoDS.hxx>
#include <algorithm>
#include <array>
#include <cmath>
#include <sstream>
#include <stdexcept>

PXR_NAMESPACE_USING_DIRECTIVE
namespace fs = std::filesystem;

namespace panai::cad {
namespace {
void registerSchema() {
    if (!UsdBrepData::IsOmniSolidResourcesPluginRegistered() &&
        !UsdBrepData::RegisterOmniSolidResourcesPlugin())
        throw std::runtime_error("Cannot load the USD-BREP omniSolid schema");
}

double maxTolerance(const TopoDS_Shape& shape) {
    double result = Precision::Confusion();
    for (TopExp_Explorer it(shape, TopAbs_VERTEX); it.More(); it.Next())
        result = std::max(result, BRep_Tool::Tolerance(TopoDS::Vertex(it.Current())));
    for (TopExp_Explorer it(shape, TopAbs_EDGE); it.More(); it.Next())
        result = std::max(result, BRep_Tool::Tolerance(TopoDS::Edge(it.Current())));
    for (TopExp_Explorer it(shape, TopAbs_FACE); it.More(); it.Next())
        result = std::max(result, BRep_Tool::Tolerance(TopoDS::Face(it.Current())));
    return result;
}

int countShapes(const TopoDS_Shape& shape, TopAbs_ShapeEnum type) {
    NCollection_IndexedMap<TopoDS_Shape, TopTools_ShapeMapHasher> items;
    TopExp::MapShapes(shape, type, items);
    return items.Extent();
}

TopoDS_Shape decode(const UsdPrim& prim) {
    UsdBrepData::UsdBrepArrayData data;
    std::string brep, error;
    if (!UsdBrep::LoadBrepArray(prim, data) || !occt::ExportBrepArrayToText(data, brep, error))
        throw std::runtime_error("Cannot read BrepArray at " + prim.GetPath().GetString() + ": " + error);
    auto readRaw = [&] {
        std::istringstream stream(brep);
        BRep_Builder builder;
        TopoDS_Shape raw;
        BRepTools::Read(raw, stream, builder);
        return raw;
    };
    TopoDS_Shape shape = readRaw();
    if (shape.IsNull()) throw std::runtime_error("USD contained an empty BrepArray");
    if (BRepCheck_Analyzer(shape).IsValid()) return shape;

    const double tolerance = maxTolerance(shape);
    const int solids = countShapes(shape, TopAbs_SOLID);
    const int faces = countShapes(shape, TopAbs_FACE);
    const int wires = countShapes(shape, TopAbs_WIRE);
    auto validRepair = [&](const TopoDS_Shape& result) {
        return !result.IsNull() && BRepCheck_Analyzer(result).IsValid() &&
               maxTolerance(result) <= tolerance + Precision::Confusion() &&
               countShapes(result, TopAbs_SOLID) == solids && countShapes(result, TopAbs_FACE) == faces &&
               countShapes(result, TopAbs_WIRE) == wires;
    };
    auto fixWires = [&](const TopoDS_Shape& input) {
        ShapeFix_Shape fixer(input);
        fixer.SetPrecision(Precision::Confusion());
        fixer.SetMaxTolerance(tolerance);
        fixer.Perform();
        return fixer.Shape();
    };
    // A seam with an invalid range needs wire repair first. For unequal UV/3-D
    // parameterizations, retry from the original bytes so an inflated tolerance
    // from a failed repair cannot leak into the next attempt.
    auto candidate = fixWires(shape);
    if (validRepair(candidate)) return candidate;
    shape = readRaw();
    BRepLib::SameParameter(shape, Precision::Confusion(), true);
    if (validRepair(shape)) return shape;
    candidate = fixWires(shape);
    if (validRepair(candidate)) return candidate;
    throw std::runtime_error("USD trim repair exceeded tolerance or changed topology");
}

TopoDS_Shape place(const TopoDS_Shape& shape, const GfMatrix4d& matrix, double mm, bool yUp) {
    if (matrix == GfMatrix4d(1.) && mm == 1. && !yUp) return shape;
    auto convert = [=](const GfVec3d& v) -> GfVec3d {
        return (yUp ? GfVec3d(v[0], -v[2], v[1]) : v) * mm;
    };
    if (matrix[0][3] != 0 || matrix[1][3] != 0 || matrix[2][3] != 0 || matrix[3][3] != 1)
        throw std::runtime_error("Expected an affine USD placement");
    const auto t = convert(matrix.ExtractTranslation());
    gp_GTrsf affine;
    for (int col = 0; col < 3; ++col) {
        const auto axis = convert(matrix.TransformDir(GfVec3d::Axis(col)));
        for (int row = 0; row < 3; ++row) {
            if (!std::isfinite(axis[row]) || !std::isfinite(t[row]))
                throw std::runtime_error("Non-finite USD placement");
            affine.SetValue(row + 1, col + 1, axis[row]);
        }
        affine.SetValue(col + 1, 4, t[col]);
    }
    if (affine.IsSingular()) throw std::runtime_error("Singular USD placement");
    // Preserve analytical surfaces under similarities. A genuine shear or
    // non-uniform scale requires the general affine BRep transform.
    gp_Trsf similarity;
    similarity.SetValues(affine(1,1), affine(1,2), affine(1,3), t[0],
                         affine(2,1), affine(2,2), affine(2,3), t[1],
                         affine(3,1), affine(3,2), affine(3,3), t[2]);
    for (int i = 1; i <= 3; ++i)
        for (int j = 1; j <= 3; ++j)
            if (std::abs(similarity.Value(i,j) - affine(i,j)) >
                std::abs(similarity.ScaleFactor()) * 1e-12)
                return BRepBuilderAPI_GTransform(shape, affine, true).Shape();
    return BRepBuilderAPI_Transform(shape, similarity, false).Shape();
}

std::array<double, 6> limits(const TopoDS_Shape& s) {
    Bnd_Box box;
    BRepBndLib::AddOptimal(s, box, false, false);
    std::array<double, 6> b;
    box.Get(b[0], b[1], b[2], b[3], b[4], b[5]);
    return b;
}

void verifyRoundTrip(const TopoDS_Shape& source, const TopoDS_Shape& result) {
    const auto a = measure(source);
    const auto b = measure(result);
    auto near = [](double x, double y) { return std::abs(x-y) <= std::max(1e-6, std::abs(x)*1e-6); };
    if (a.solids != b.solids || a.faces != b.faces ||
        countShapes(source, TopAbs_WIRE) != countShapes(result, TopAbs_WIRE) ||
        a.sphericalFaces != b.sphericalFaces || a.cylindricalFaces != b.cylindricalFaces ||
        !near(a.solidVolume, b.solidVolume) || !near(a.surfaceArea, b.surfaceArea))
        throw std::runtime_error("USD-BREP round trip changed topology, analytical surfaces, area or volume");
    const auto first = limits(source);
    const auto second = limits(result);
    const double tolerance = std::max(1e-5, maxTolerance(source) * 2);
    for (std::size_t i = 0; i < first.size(); ++i)
        if (std::abs(first[i] - second[i]) > tolerance)
            throw std::runtime_error("USD-BREP round trip changed the CAD bounds");
}
}

TopoDS_Shape readUsdBrep(const fs::path& path) {
    registerSchema();
    const auto stage = UsdStage::Open(path.string());
    if (!stage) throw std::runtime_error("Could not open USD");
    const double mm = UsdGeomGetStageMetersPerUnit(stage) * 1000.;
    const auto up = UsdGeomGetStageUpAxis(stage);
    if (!std::isfinite(mm) || mm <= 0 || (up != UsdGeomTokens->y && up != UsdGeomTokens->z))
        throw std::runtime_error("USD contains invalid length units or up axis");

    UsdGeomXformCache transforms;
    BRep_Builder builder;
    TopoDS_Compound group;
    builder.MakeCompound(group);
    int count = 0;
    TopoDS_Shape single;
    for (const auto& prim : UsdPrimRange::Stage(stage, UsdTraverseInstanceProxies())) {
        if (prim.GetTypeName() != TfToken("BrepArray")) continue;
        single = place(decode(prim), transforms.GetLocalToWorldTransform(prim), mm, up == UsdGeomTokens->y);
        builder.Add(group, single);
        ++count;
    }
    if (count == 0) throw std::runtime_error("No BrepArray prims in USD");
    const TopoDS_Shape result = count == 1 ? single : static_cast<TopoDS_Shape>(group);
    if (!BRepCheck_Analyzer(result).IsValid()) throw std::runtime_error("USD placement produced invalid topology");
    return result;
}

void writeUsdBrep(const TopoDS_Shape& shape, const fs::path& destination) {
    const auto ext = destination.extension();
    if (ext != ".usda" && ext != ".usdc" && ext != ".usd") throw std::invalid_argument("Expected a USD file");
    registerSchema();
    std::ostringstream text;
    BRepTools::Write(shape, text, false, false, TopTools_FormatVersion_CURRENT);
    const auto stage = UsdStage::CreateInMemory();
    if (!stage || !UsdGeomSetStageMetersPerUnit(stage, .001) || !UsdGeomSetStageUpAxis(stage, UsdGeomTokens->z))
        throw std::runtime_error("Could not create millimeter Z-up USD stage");
    const SdfPath root("/World");
    stage->SetDefaultPrim(UsdGeomXform::Define(stage, root).GetPrim());
    std::string error;
    if (!occt::ConvertOcctTextToUsd(text.str(), stage, root, error))
        throw std::runtime_error("Could not author the USD-BREP geometry: " + error);
    StagedFile target(destination);
    if (!stage->GetRootLayer()->Export(target.path().string())) throw std::runtime_error("USD export failed");
    verifyRoundTrip(shape, readUsdBrep(target.path()));
    target.publish();
}
}

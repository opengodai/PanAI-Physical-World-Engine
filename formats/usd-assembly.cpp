#include "usd-assembly.hpp"
#include <pxr/base/gf/vec3d.h>
#include <pxr/usd/usd/references.h>
#include <pxr/usd/usd/stage.h>
#include <pxr/usd/usdGeom/metrics.h>
#include <pxr/usd/usdGeom/xform.h>
#include <cmath>
#include <cstdlib>
#include <stdexcept>
#include <string>

PXR_NAMESPACE_USING_DIRECTIVE

namespace fs = std::filesystem;

namespace {
class StagingDirectory {
public:
    explicit StagingDirectory(const fs::path& parent) {
        auto pattern = (parent / ".panai-usd-XXXXXX").string();
        if (!mkdtemp(pattern.data())) throw std::runtime_error("Could not stage the USD assembly");
        path = pattern;
    }

    ~StagingDirectory() {
        std::error_code ignored;
        fs::remove_all(path, ignored);
    }

    fs::path path;
};

bool usdExtension(const fs::path& path) {
    const auto extension = path.extension();
    return extension == ".usd" || extension == ".usda" || extension == ".usdc";
}
}

void panai::assembleUsd(const fs::path& output, const std::vector<fs::path>& assets) {
    const auto destination = fs::absolute(output);
    if (!usdExtension(destination) || assets.empty())
        throw std::invalid_argument("Expected a USD output and one or more USD input assets");

    const auto parent = fs::canonical(destination.parent_path());
    const auto stage = UsdStage::CreateInMemory();
    if (!stage || !UsdGeomSetStageMetersPerUnit(stage, 1.) ||
        !UsdGeomSetStageUpAxis(stage, UsdGeomTokens->z))
        throw std::runtime_error("Could not initialize the Z-up assembly in meters");
    const SdfPath worldPath("/World");
    const auto world = UsdGeomXform::Define(stage, worldPath);
    stage->SetDefaultPrim(world.GetPrim());

    for (std::size_t index = 0; index < assets.size(); ++index) {
        const auto& file = assets[index];
        if (!usdExtension(file) || !fs::is_regular_file(file))
            throw std::invalid_argument("Expected a local .usd, .usda or .usdc asset");
        const auto source = fs::canonical(file);
        const auto asset = UsdStage::Open(source.string(), UsdStage::LoadNone);
        if (!asset || !asset->GetDefaultPrim())
            throw std::runtime_error("USD asset needs a default prim: " + file.filename().string());
        const double meters = UsdGeomGetStageMetersPerUnit(asset);
        const auto up = UsdGeomGetStageUpAxis(asset);
        if (!std::isfinite(meters) || meters <= 0 ||
            (up != UsdGeomTokens->y && up != UsdGeomTokens->z))
            throw std::runtime_error("USD asset has invalid units or up axis");

        const auto path = worldPath.AppendChild(TfToken("Asset_" + std::to_string(index + 1)));
        const auto placement = UsdGeomXform::Define(stage, path);
        placement.GetPrim().SetDisplayName(file.stem().string());
        if (up == UsdGeomTokens->y && !placement.AddRotateXOp().Set(90.f))
            throw std::runtime_error("Could not author the asset axis conversion");
        if (meters != 1. && !placement.AddScaleOp(UsdGeomXformOp::PrecisionDouble).Set(GfVec3d(meters)))
            throw std::runtime_error("Could not author the asset unit conversion");

        auto relative = source.lexically_relative(parent).generic_string();
        if (relative.empty()) throw std::runtime_error("Could not anchor the asset reference");
        if (relative.rfind("../", 0) != 0) relative.insert(0, "./");
        const auto model = stage->DefinePrim(path.AppendChild(TfToken("Model")));
        // Author the reference directly in the in-memory layer so it resolves beside the exported file.
        if (!model.GetReferences().AddReference(relative, asset->GetDefaultPrim().GetPath()))
            throw std::runtime_error("Could not author the USD asset reference");
    }

    const StagingDirectory scratch(parent);
    const auto staged = scratch.path / destination.filename();
    if (!stage->GetRootLayer()->Export(staged.string()))
        throw std::runtime_error("Could not serialize the USD assembly");
    fs::create_hard_link(staged, destination);
}

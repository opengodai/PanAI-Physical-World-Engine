#include <pxr/usd/usd/stage.h>
#include <pxr/usd/usdGeom/mesh.h>
#include <pxr/usd/usdGeom/metrics.h>
#include <pxr/usd/usdGeom/xformCache.h>
#include <iostream>

PXR_NAMESPACE_USING_DIRECTIVE

int main(int argc, char** argv) {
    if (argc != 2) return 1;
    const auto stage = UsdStage::Open(argv[1]);
    if (!stage || stage->GetDefaultPrim().GetPath() != SdfPath("/World") ||
        UsdGeomGetStageMetersPerUnit(stage) != 1. ||
        UsdGeomGetStageUpAxis(stage) != UsdGeomTokens->z)
        return 2;
    GfVec3d expected[] = {{0., 0., 2.}, {3., 0., 0.}};
    UsdGeomXformCache cache;
    for (int i = 0; i < 2; ++i) {
        const SdfPath path("/World/Asset_" + std::to_string(i + 1) + "/Model/Geometry");
        const auto mesh = UsdGeomMesh::Get(stage, path);
        if (!mesh || (cache.GetLocalToWorldTransform(mesh.GetPrim()).ExtractTranslation() -
                      expected[i]).GetLength() > 1e-8) {
            std::cerr << "Wrong geometry or world position at " << path << '\n';
            return 3;
        }
    }
    return 0;
}

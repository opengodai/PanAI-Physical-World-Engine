#include "glb.hpp"
#include <pxr/usd/sdf/layer.h>
#include <pxr/usd/usd/primRange.h>
#include <pxr/usd/usd/stage.h>
#include <pxr/usd/usdGeom/mesh.h>
#include <pxr/usd/usdGeom/metrics.h>
#include <pxr/usd/usdGeom/xformCache.h>
#include <unordered_set>

PXR_NAMESPACE_USING_DIRECTIVE

int main(int argc, char** argv) {
    if (argc != 3) return 64;
    try {
        const auto layer = SdfLayer::FindOrOpen(argv[1]);
        if (!layer || !layer->GetExternalReferences().empty()) throw std::runtime_error("需要自包含的 USD 图层");
        const auto stage = UsdStage::Open(layer, UsdStage::LoadNone);
        if (!stage) throw std::runtime_error("USD 场景读取失败");
        const double scale = UsdGeomGetStageMetersPerUnit(stage);
        if (!std::isfinite(scale) || scale <= 0) throw std::runtime_error("USD 长度单位无效");
        const bool z_up = UsdGeomGetStageUpAxis(stage) == UsdGeomTokens->z;
        UsdGeomXformCache transforms;
        std::vector<bim::Point> points;
        std::vector<std::uint32_t> triangles;
        unsigned breps = 0;
        bool has_mesh = false;
        for (const auto& prim : UsdPrimRange::Stage(stage, UsdTraverseInstanceProxies())) {
            breps += prim.GetTypeName() == TfToken("BrepArray");
            has_mesh = has_mesh || prim.IsA<UsdGeomMesh>();
        }
        if (breps) {
            if (breps != 1 || has_mesh) throw std::runtime_error("当前 USD-BREP 预览仅接受一个精确实体且无混合网格的文件");
            return 78;
        }
        for (const auto& prim : UsdPrimRange::Stage(stage, UsdTraverseInstanceProxies())) {
            const UsdGeomMesh mesh(prim);
            if (!mesh || mesh.ComputeVisibility() == UsdGeomTokens->invisible) continue;
            VtVec3fArray local;
            VtIntArray counts, indices, hole_values;
            if (!mesh.GetPointsAttr().Get(&local) || !mesh.GetFaceVertexCountsAttr().Get(&counts) ||
                !mesh.GetFaceVertexIndicesAttr().Get(&indices)) throw std::runtime_error("USD 网格缺少拓扑");
            mesh.GetHoleIndicesAttr().Get(&hole_values);
            std::unordered_set<int> holes(hole_values.begin(), hole_values.end());
            if (local.size() + points.size() > bim::vertex_limit) throw std::runtime_error("USD 超出顶点预算");
            const auto transform = transforms.GetLocalToWorldTransform(prim);
            TfToken orientation;
            mesh.GetOrientationAttr().Get(&orientation);
            const bool reverse = (orientation == UsdGeomTokens->leftHanded) != (transform.GetDeterminant() < 0);
            const auto start = points.size();
            for (const auto& p : local) {
                const auto world = transform.Transform(GfVec3d(p)) * scale;
                points.push_back({float(world[0]), float(world[z_up ? 2 : 1]), float(z_up ? -world[1] : world[2])});
            }
            std::size_t offset = 0;
            for (std::size_t f = 0; f < counts.size(); ++f) {
                const int n = counts[f];
                if (n < 3 || n > 64 || offset + n > indices.size()) throw std::runtime_error("USD 面拓扑无效");
                for (int i = 0; i < n; ++i)
                    if (indices[offset + i] < 0 || std::size_t(indices[offset + i]) >= local.size())
                        throw std::runtime_error("USD 顶点引用无效");
                if (!holes.count(f)) {
                    if (n > 3) {
                        const auto vertex = [&](int i) { return GfVec3d(local[indices[offset + i % n]]); };
                        const auto normal = GfCross(vertex(1) - vertex(0), vertex(2) - vertex(1)).GetNormalized();
                        if (normal.GetLength() < .5) throw std::runtime_error("USD 含退化多边形");
                        for (int i = 0; i < n; ++i)
                            if (GfDot(normal, GfCross(vertex(i+1)-vertex(i), vertex(i+2)-vertex(i+1))) < -1e-9 ||
                                std::abs(GfDot(normal, vertex(i)-vertex(0))) > 1e-7)
                                throw std::runtime_error("USD 含凹面或非平面多边形，需要先三角化");
                    }
                    if (triangles.size() + 3 * (n - 2) > bim::index_limit) throw std::runtime_error("USD 超出三角面预算");
                    const auto index = [&](int i) { return static_cast<std::uint32_t>(start + indices[offset + i]); };
                    for (int i = 1; i + 1 < n; ++i) {
                        triangles.push_back(index(0)); triangles.push_back(index(reverse ? i + 1 : i));
                        triangles.push_back(index(reverse ? i : i + 1));
                    }
                }
                offset += n;
            }
            if (offset != indices.size()) throw std::runtime_error("USD 索引数量不符");
        }
        if (triangles.empty()) throw std::runtime_error("USD 文件没有可显示网格");
        bim::glb(argv[2], "OpenUSD", points, triangles);
        return 0;
    } catch (const std::exception& error) {
        std::cout << error.what() << '\n';
        return 65;
    }
}

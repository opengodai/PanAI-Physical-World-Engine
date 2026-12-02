#include "glb.hpp"
#include <open3d/io/PointCloudIO.h>
#include <open3d/io/TriangleMeshIO.h>
#include <string_view>

namespace {

std::vector<bim::Point> positions(const std::vector<Eigen::Vector3d>& values) {
    std::vector<bim::Point> result;
    result.reserve(values.size());
    for (const auto& value : values)
        result.push_back({static_cast<float>(value.x()), static_cast<float>(value.y()), static_cast<float>(value.z())});
    return result;
}

std::vector<bim::Point> colors(const std::vector<Eigen::Vector3d>& values) {
    auto result = positions(values);
    for (auto& color : result) {
        for (auto& component : color) {
            if (!std::isfinite(component)) throw std::runtime_error("地图颜色包含非有限值");
            component = std::clamp(component, 0.f, 1.f);
        }
    }
    return result;
}

void preview_mesh(const char* input, const char* output) {
    open3d::geometry::TriangleMesh mesh;
    if (!open3d::io::ReadTriangleMesh(input, mesh) || mesh.vertices_.empty() || mesh.triangles_.empty() ||
        mesh.vertices_.size() > bim::vertex_limit || mesh.triangles_.size() > bim::index_limit / 3)
        throw std::runtime_error("三角网格读取失败或超出预览范围");
    std::vector<std::uint32_t> indices;
    indices.reserve(mesh.triangles_.size() * 3);
    for (const auto& triangle : mesh.triangles_) {
        for (int axis = 0; axis < 3; ++axis) {
            const int index = triangle[axis];
            if (index < 0 || static_cast<std::size_t>(index) >= mesh.vertices_.size())
                throw std::runtime_error("网格索引超出顶点范围");
            indices.push_back(static_cast<std::uint32_t>(index));
        }
    }
    bim::glb(output, "Open3D", positions(mesh.vertices_), indices,
             mesh.HasVertexColors() ? colors(mesh.vertex_colors_) : std::vector<bim::Point>{});
}

}

int main(int argc, char** argv) {
    const bool mesh = argc == 4 && std::string_view(argv[1]) == "--mesh";
    if (argc != 3 && !mesh) return 64;
    try {
        if (mesh) {
            preview_mesh(argv[2], argv[3]);
            return 0;
        }
        open3d::geometry::PointCloud cloud;
        if (!open3d::io::ReadPointCloud(argv[1], cloud) || cloud.points_.empty() ||
            cloud.points_.size() > bim::vertex_limit) throw std::runtime_error("点云读取失败或超出预览范围");
        bim::glb(argv[2], "Open3D", positions(cloud.points_), {},
                 cloud.HasColors() ? colors(cloud.colors_) : std::vector<bim::Point>{});
        return 0;
    } catch (const std::exception& error) {
        std::cout << error.what() << '\n';
        return 65;
    }
}

#include "glb.hpp"
#include <open3d/io/PointCloudIO.h>

int main(int argc, char** argv) {
    if (argc != 3) return 64;
    try {
        open3d::geometry::PointCloud cloud;
        if (!open3d::io::ReadPointCloud(argv[1], cloud) || cloud.points_.empty() ||
            cloud.points_.size() > bim::vertex_limit) throw std::runtime_error("点云读取失败或超出预览范围");
        std::vector<bim::Point> points, colors;
        points.reserve(cloud.points_.size());
        for (const auto& p : cloud.points_)
            points.push_back({static_cast<float>(p.x()), static_cast<float>(p.y()), static_cast<float>(p.z())});
        if (cloud.HasColors()) {
            colors.reserve(cloud.colors_.size());
            for (const auto& c : cloud.colors_) colors.push_back({
                static_cast<float>(std::clamp(c.x(), 0., 1.)), static_cast<float>(std::clamp(c.y(), 0., 1.)),
                static_cast<float>(std::clamp(c.z(), 0., 1.))});
        }
        bim::glb(argv[2], "Open3D", points, {}, colors);
        return 0;
    } catch (const std::exception& error) {
        std::cout << error.what() << '\n';
        return 65;
    }
}

#include <open3d/io/ImageIO.h>
#include <open3d/io/TriangleMeshIO.h>
#include <open3d/t/io/PointCloudIO.h>
#include <open3d/visualization/gui/Application.h>
#include <open3d/visualization/rendering/Camera.h>
#include <open3d/visualization/rendering/MaterialRecord.h>
#include <open3d/visualization/rendering/Open3DScene.h>
#include <open3d/visualization/rendering/filament/FilamentEngine.h>
#include <open3d/visualization/rendering/filament/FilamentRenderer.h>
#include <Eigen/Geometry>
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <fstream>
#include <iostream>
#include <memory>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

namespace {
using namespace open3d;
namespace rendering = visualization::rendering;

Eigen::Vector3d vector(std::istream& input) {
    Eigen::Vector3d value;
    if (!(input >> value.x() >> value.y() >> value.z()) || !value.allFinite())
        throw std::runtime_error("Invalid observation vector");
    return value;
}

Eigen::Matrix4d pose(std::istream& input) {
    const auto position = vector(input);
    Eigen::Quaterniond rotation;
    if (!(input >> rotation.x() >> rotation.y() >> rotation.z() >> rotation.w())
        || !rotation.coeffs().allFinite() || std::abs(rotation.norm() - 1.) > 1e-6)
        throw std::runtime_error("Invalid observation rotation");
    Eigen::Matrix4d result = Eigen::Matrix4d::Identity();
    result.block<3, 3>(0, 0) = rotation.toRotationMatrix();
    result.block<3, 1>(0, 3) = position;
    return result;
}

void write_depth(const geometry::Image& depth, int width, int height) {
    if (depth.width_ != width || depth.height_ != height || depth.num_of_channels_ != 1
        || depth.bytes_per_channel_ != sizeof(float))
        throw std::runtime_error("Open3D returned an invalid depth image");
    std::ofstream out("observation-depth.pfm", std::ios::binary);
    const uint16_t marker = 1;
    const bool little = *reinterpret_cast<const unsigned char*>(&marker) == 1;
    const auto stride = static_cast<std::size_t>(width) * sizeof(float);
    if (depth.data_.size() != stride * height)
        throw std::runtime_error("Open3D depth byte count does not match the image shape");
    out << "Pf\n" << width << ' ' << height << '\n' << (little ? "-1.0\n" : "1.0\n");
    for (int row = height - 1; row >= 0; --row) {
        out.write(reinterpret_cast<const char*>(depth.data_.data() + row * stride), stride);
    }
    out.close();
    if (!out)
        throw std::runtime_error("Could not write observation depth");
}

void render(const char* source, const char* resources) {
    std::ifstream input("observation-native.txt");
    int width, height;
    double fov, near, far;
    if (!(input >> width >> height >> fov >> near >> far)
        || width < 16 || width > 1920 || height < 16 || height > 1080
        || !(fov >= 10. && fov <= 150. && near >= .001 && far > near && far <= 10000.))
        throw std::runtime_error("Invalid observation camera");
    const auto eye = vector(input);
    const auto target = vector(input);
    const auto up = vector(input);
    if ((target - eye).cross(up).norm() < 1e-8)
        throw std::runtime_error("Observation camera has a degenerate basis");
    const auto gaussian_pose = pose(input);
    int use_mesh;
    if (!(input >> use_mesh) || (use_mesh != 0 && use_mesh != 1))
        throw std::runtime_error("Invalid observation mesh flag");
    const auto mesh_pose = use_mesh ? pose(input) : Eigen::Matrix4d(Eigen::Matrix4d::Identity());
    int count;
    if (!(input >> count) || count < 0 || count > 16)
        throw std::runtime_error("Invalid observation rigid body count");

    t::geometry::PointCloud splats;
    if (!t::io::ReadPointCloud(source, splats) || !splats.IsGaussianSplat() ||
        !splats.HasPointPositions() || splats.GetPointPositions().GetLength() > 2'000'000)
        throw std::runtime_error("Expected a bounded Gaussian PLY or SPLAT cloud");
    geometry::TriangleMesh mesh;
    if (use_mesh && (!io::ReadTriangleMesh("observation-collision.ply", mesh)
                     || mesh.vertices_.size() < 3 || mesh.vertices_.size() > 2'000'000
                     || mesh.triangles_.empty() || mesh.triangles_.size() > 2'000'000))
        throw std::runtime_error("Could not load the archived observation mesh");
    if (use_mesh) {
        for (const auto& vertex : mesh.vertices_) {
            if (!vertex.allFinite())
                throw std::runtime_error("Observation mesh contains a non-finite vertex");
        }
        for (const auto& triangle : mesh.triangles_) {
            if (triangle.minCoeff() < 0 || static_cast<std::size_t>(triangle.maxCoeff()) >= mesh.vertices_.size())
                throw std::runtime_error("Observation mesh index is out of range");
        }
    }

    std::vector<std::shared_ptr<geometry::TriangleMesh>> bodies;
    std::vector<Eigen::Matrix4d> body_poses;
    for (int index = 0; index < count; ++index) {
        const auto size = vector(input);
        if (size.minCoeff() <= 0. || size.maxCoeff() > 10.)
            throw std::runtime_error("Invalid observation box dimensions");
        auto body = geometry::TriangleMesh::CreateBox(size.x(), size.y(), size.z());
        body->Translate(-size * .5);
        bodies.push_back(std::move(body));
        body_poses.push_back(pose(input));
    }

    auto& app = visualization::gui::Application::GetInstance();
    rendering::EngineInstance::SelectBackend(rendering::RenderingType::kVulkan);
    app.Initialize(resources);
    {
        rendering::FilamentRenderer renderer(rendering::EngineInstance::GetInstance(), width, height,
                                             rendering::EngineInstance::GetResourceManager());
        rendering::Open3DScene scene(renderer);
        scene.SetBackground({0.f, 0.f, 0.f, 1.f});
        scene.ShowSkybox(false);
        scene.SetViewport(0, 0, width, height);
        scene.GetCamera()->SetProjection(fov, static_cast<double>(width) / height, near, far,
                                         rendering::Camera::FovType::Vertical);
        scene.GetCamera()->LookAt(target.cast<float>(), eye.cast<float>(), up.normalized().cast<float>());
        rendering::MaterialRecord gaussian_material;
        gaussian_material.shader = "gaussianSplat";
        gaussian_material.gaussian_splat_sh_degree = std::min(2, splats.GaussianSplatGetSHOrder());
        scene.AddGeometry("gaussian", &splats, gaussian_material, false);
        if (!scene.HasGeometry("gaussian"))
            throw std::runtime_error("Open3D could not register the Gaussian geometry");
        scene.SetGeometryTransform("gaussian", gaussian_pose);
        rendering::MaterialRecord opaque;
        opaque.shader = "defaultUnlit";
        opaque.base_color = Eigen::Vector4f(.62f, .64f, .67f, 1.f);
        if (use_mesh) {
            scene.AddGeometry("collision", &mesh, opaque, false);
            if (!scene.HasGeometry("collision"))
                throw std::runtime_error("Open3D could not register the collision geometry");
            scene.SetGeometryTransform("collision", mesh_pose);
        }
        for (int index = 0; index < count; ++index) {
            const auto name = "body-" + std::to_string(index);
            scene.AddGeometry(name, bodies[index].get(), opaque, false);
            if (!scene.HasGeometry(name))
                throw std::runtime_error("Open3D could not register a simulated body");
            scene.SetGeometryTransform(name, body_poses[index]);
        }
        auto color = app.RenderToImage(renderer, scene.GetView(), scene.GetScene(), width, height);
        auto depth = app.RenderToDepthImage(renderer, scene.GetView(), scene.GetScene(), width, height, true);
        if (!color || color->width_ != width || color->height_ != height || !depth
            || !io::WriteImage("observation-rgb.png", *color))
            throw std::runtime_error("Open3D did not produce both observation buffers");
        write_depth(*depth, width, height);
    }
    rendering::EngineInstance::DestroyInstance();
    std::cout << "{\"engine\":\"Open3D\",\"width\":" << width << ",\"height\":" << height
              << ",\"splatCount\":" << splats.GetPointPositions().GetLength() << "}\n";
}
}

int main(int argc, char** argv) {
    if (argc != 3)
        return 64;
    try {
        render(argv[1], argv[2]);
        return 0;
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 65;
    }
}

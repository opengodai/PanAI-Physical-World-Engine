#include <open3d/core/CUDAUtils.h>
#include <open3d/core/EigenConverter.h>
#include <open3d/pipelines/registration/Feature.h>
#include <open3d/pipelines/registration/Registration.h>
#include <open3d/t/io/PointCloudIO.h>
#include <open3d/t/pipelines/registration/Registration.h>
#include <open3d/utility/Logging.h>
#include <panai/staged-file.hpp>
#include <cmath>
#include <iomanip>
#include <iostream>
#include <optional>
#include <stdexcept>
#include <string>

namespace core = open3d::core;
namespace geometry = open3d::t::geometry;
namespace io = open3d::t::io;
namespace registration = open3d::t::pipelines::registration;
namespace coarse = open3d::pipelines::registration;
namespace fs = std::filesystem;

namespace {
double positive(const std::string& value) {
    std::size_t consumed = 0;
    const double number = std::stod(value, &consumed);
    if (consumed != value.size() || !std::isfinite(number) || number <= 0)
        throw std::invalid_argument("Expected a finite positive distance");
    return number;
}

core::Device deviceFor(const std::string& request) {
    if (request == "auto") return core::Device(core::cuda::IsAvailable() ? "CUDA:0" : "CPU:0");
    if (request == "cpu") return core::Device("CPU:0");
    if (request.rfind("cuda:", 0) != 0) throw std::invalid_argument("Expected auto, cpu or cuda:N");
    const std::string ordinal = request.substr(5);
    if (ordinal.empty() || ordinal.find_first_not_of("0123456789") != std::string::npos)
        throw std::invalid_argument("Invalid CUDA ordinal");
    const int id = std::stoi(ordinal);
    if (id >= core::cuda::DeviceCount()) throw std::invalid_argument("CUDA device is unavailable");
    return core::Device("CUDA", id);
}

geometry::PointCloud readCloud(const std::string& file, const core::Device& device) {
    geometry::PointCloud input;
    if (!io::ReadPointCloud(file, input) || !input.HasPointPositions())
        throw std::runtime_error("Could not read point cloud positions");
    auto cloud = std::get<0>(input.RemoveNonFinitePoints());
    if (!cloud.HasPointPositions() || cloud.GetPointPositions().GetLength() < 3)
        throw std::invalid_argument("Both clouds need at least three finite points");
    cloud.SetPointPositions(cloud.GetPointPositions().To(core::Float64));
    return cloud.To(device);
}

core::Tensor globalPose(const geometry::PointCloud& source, const geometry::PointCloud& target,
                        double voxel) {
    const double threshold = voxel * 1.5;
    if (!std::isfinite(voxel * 5.0))
        throw std::invalid_argument("Global voxel size is too large");
    auto prepare = [voxel](const geometry::PointCloud& cloud) {
        auto points = cloud.To(core::Device("CPU:0")).ToLegacy().VoxelDownSample(voxel);
        if (points->points_.size() < 16)
            throw std::invalid_argument("Global registration requires at least 16 points after downsampling");
        points->EstimateNormals(open3d::geometry::KDTreeSearchParamHybrid(voxel * 2, 30));
        if (!cloud.HasPointNormals()) points->OrientNormalsTowardsCameraLocation(points->GetCenter());
        return points;
    };
    const auto a = prepare(source);
    const auto b = prepare(target);
    const open3d::geometry::KDTreeSearchParamHybrid neighbors(voxel * 5, 100);
    const auto featuresA = coarse::ComputeFPFHFeature(*a, neighbors);
    const auto featuresB = coarse::ComputeFPFHFeature(*b, neighbors);
    const coarse::CorrespondenceCheckerBasedOnEdgeLength edgeCheck(0.9);
    const coarse::CorrespondenceCheckerBasedOnDistance distanceCheck(threshold);
    const auto result = coarse::RegistrationRANSACBasedOnFeatureMatching(
        *a, *b, *featuresA, *featuresB, true, threshold, coarse::TransformationEstimationPointToPoint(),
        3, {edgeCheck, distanceCheck}, coarse::RANSACConvergenceCriteria(100000, 0.999));
    if (!result.transformation_.allFinite() || !std::isfinite(result.fitness_) ||
        result.fitness_ < 0.1 || result.correspondence_set_.size() < 8)
        throw std::runtime_error("No reliable global alignment. Check overlap and sampling scale");
    return core::eigen_converter::EigenMatrixToTensor(result.transformation_);
}

int64_t fuse(geometry::PointCloud& source, const geometry::PointCloud& target,
             const core::Tensor& transform, double voxel, const fs::path& file) {
    if (file.extension() != ".npz" && file.extension() != ".ply")
        throw std::invalid_argument("Expected a new .npz or .ply cloud");
    if (source.GetPointAttr().GetKeySet() != target.GetPointAttr().GetKeySet())
        throw std::invalid_argument("Both clouds must have matching attributes for fusion");
    source.Transform(transform);
    const auto merged = target.Append(source).VoxelDownSample(voxel).To(core::Device("CPU:0"));
    const auto count = merged.GetPointPositions().GetLength();
    if (count == 0) throw std::runtime_error("Fusion produced no points");
    panai::StagedFile output(file);
    geometry::PointCloud reopened;
    if (!io::WritePointCloud(output.path().string(), merged) ||
        !io::ReadPointCloud(output.path().string(), reopened) || !reopened.HasPointPositions() ||
        reopened.GetPointPositions().GetLength() != count ||
        reopened.GetPointAttr().GetKeySet() != merged.GetPointAttr().GetKeySet())
        throw std::runtime_error("Fused cloud failed readback");
    for (const auto& [name, expected] : merged.GetPointAttr()) {
        const auto& actual = reopened.GetPointAttr(name);
        if (actual.GetShape() != expected.GetShape() ||
            !actual.To(core::Float64).AllClose(expected.To(core::Float64), 1e-7, 1e-7))
            throw std::runtime_error("Fused cloud attribute failed readback: " + name);
    }
    output.publish();
    return count;
}
}

int main(int argc, char** argv) {
    open3d::utility::Logger::GetInstance().SetPrintFunction(
        [](const std::string& message) { std::cerr << message; });
    if (argc < 4) {
        std::cerr << "Usage: panai-register SOURCE TARGET MAX_DISTANCE [--device auto|cpu|cuda:N] "
                     "[--global VOXEL_SIZE] "
                     "[--fuse VOXEL_SIZE OUTPUT.ply|OUTPUT.npz]\n";
        return 64;
    }
    try {
        const double distance = positive(argv[3]);
        std::string backend = "auto";
        std::optional<fs::path> output;
        std::optional<double> globalVoxel;
        double voxel = 0;
        for (int i = 4; i < argc;) {
            const std::string option = argv[i++];
            if (option == "--device" && i < argc) {
                backend = argv[i++];
            } else if (option == "--global" && i < argc) {
                globalVoxel = positive(argv[i++]);
            } else if (option == "--fuse" && i + 1 < argc) {
                voxel = positive(argv[i++]);
                output = argv[i++];
            } else {
                throw std::invalid_argument("Invalid registration option");
            }
        }
        const auto device = deviceFor(backend);
        auto source = readCloud(argv[1], device);
        const auto target = readCloud(argv[2], device);
        const auto initial = globalVoxel ? globalPose(source, target, *globalVoxel)
                                         : core::Tensor::Eye(4, core::Float64, core::Device("CPU:0"));
        const auto result = registration::ICP(source, target, distance, initial);
        const auto& pairs = result.correspondences_;
        if (pairs.GetDevice() != device ||
            pairs.Ge(0).To(core::Int64).Sum({0}).Item<int64_t>() < 3 ||
            !std::isfinite(result.fitness_) || !std::isfinite(result.inlier_rmse_))
            throw std::runtime_error("No valid registration with three correspondences on the requested device");
        if (globalVoxel && result.fitness_ < 0.1)
            throw std::runtime_error("Global alignment has insufficient overlap after refinement");
        const auto matrix = core::eigen_converter::TensorToEigenMatrixXd(result.transformation_);
        if (!matrix.allFinite()) throw std::runtime_error("Non-finite ICP transform");
        const auto fused = output ? fuse(source, target, result.transformation_, voxel, *output) : 0;
        std::cout << std::setprecision(17) << "{\"backend\":\"" << (device.IsCUDA() ? "cuda" : "cpu")
                  << "\",\"fitness\":" << result.fitness_ << ",\"inlierRmse\":" << result.inlier_rmse_;
        if (device.IsCUDA()) std::cout << ",\"cudaDevice\":" << device.GetID();
        if (globalVoxel) std::cout << ",\"initialization\":\"fpfh-ransac\",\"initializationBackend\":\"cpu\"";
        if (output) std::cout << ",\"fusedPoints\":" << fused;
        std::cout << ",\"sourceToTarget\":[";
        for (int row = 0; row < 4; ++row) {
            if (row) std::cout << ',';
            std::cout << '[';
            for (int column = 0; column < 4; ++column) {
                if (column) std::cout << ',';
                std::cout << matrix(row, column);
            }
            std::cout << ']';
        }
        std::cout << "]}\n";
        return 0;
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 65;
    }
}

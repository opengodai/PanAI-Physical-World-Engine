#include <open3d/io/PointCloudIO.h>
#include <open3d/pipelines/registration/Registration.h>
#include <cmath>
#include <iomanip>
#include <iostream>
#include <stdexcept>
#include <string>

namespace registration = open3d::pipelines::registration;

int main(int argc, char** argv) {
    if (argc != 4) {
        std::cerr << "Usage: panai-register SOURCE TARGET MAX_DISTANCE\n";
        return 64;
    }
    try {
        const std::string distanceText(argv[3]);
        std::size_t consumed = 0;
        const double distance = std::stod(distanceText, &consumed);
        if (consumed != distanceText.size() || !std::isfinite(distance) || distance <= 0)
            throw std::invalid_argument("MAX_DISTANCE must be finite and positive");

        open3d::geometry::PointCloud source, target;
        const open3d::io::ReadPointCloudOption readOptions("auto", true, true);
        if (!open3d::io::ReadPointCloud(argv[1], source, readOptions) ||
            !open3d::io::ReadPointCloud(argv[2], target, readOptions) ||
            source.points_.size() < 3 || target.points_.size() < 3)
            throw std::runtime_error("Both clouds need at least three finite points");

        const auto result = registration::RegistrationICP(
            source, target, distance, Eigen::Matrix4d::Identity(),
            registration::TransformationEstimationPointToPoint());
        if (result.correspondence_set_.size() < 3 || !result.transformation_.allFinite() ||
            !std::isfinite(result.fitness_) || !std::isfinite(result.inlier_rmse_))
            throw std::runtime_error("No valid registration with at least three correspondences");

        std::cout << std::setprecision(17) << "{\"backend\":\"cpu\",\"fitness\":"
                  << result.fitness_ << ",\"inlierRmse\":" << result.inlier_rmse_
                  << ",\"sourceToTarget\":[";
        for (int row = 0; row < 4; ++row) {
            if (row) std::cout << ',';
            std::cout << '[';
            for (int column = 0; column < 4; ++column) {
                if (column) std::cout << ',';
                std::cout << result.transformation_(row, column);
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

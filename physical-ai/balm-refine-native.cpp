#include <cmath>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <pcl/io/pcd_io.h>
#include <ros/time.h>
#include "bavoxel.hpp"

namespace {
struct VoxelMap {
    std::unordered_map<VOXEL_LOC, OCTO_TREE_ROOT*> entries;
    ~VoxelMap() {
        for (auto& entry : entries) {
            delete entry.second;
        }
    }
};

pcl::PointCloud<PointType> load_scan(int index) {
    const auto name = "balm-scan-" + std::to_string(index) + ".pcd";
    pcl::PCDReader reader;
    pcl::PCLPointCloud2 header;
    if (reader.readHeader(name, header) < 0
        || static_cast<std::uint64_t>(header.width) * header.height > 250000) {
        throw std::runtime_error("Invalid BALM scan header");
    }
    pcl::PointCloud<pcl::PointXYZ> xyz;
    if (reader.read(name, xyz) < 0 || xyz.size() < 30 || xyz.size() > 250000) {
        throw std::runtime_error("Invalid BALM scan");
    }
    pcl::PointCloud<PointType> cloud;
    cloud.reserve(xyz.size());
    for (const auto& point : xyz) {
        const Eigen::Vector3d value(point.x, point.y, point.z);
        if (!value.allFinite() || value.cwiseAbs().maxCoeff() > 10000.) {
            throw std::runtime_error("Invalid BALM point coordinates");
        }
        PointType record{};
        record.x = point.x;
        record.y = point.y;
        record.z = point.z;
        cloud.push_back(record);
    }
    return cloud;
}
}

int main() {
    try {
        ros::Time::init();
        std::ifstream input("balm-native-input.txt");
        if (!(input >> win_size >> voxel_size) || win_size < 3 || win_size > 20
            || !std::isfinite(voxel_size) || voxel_size < 0.1 || voxel_size > 10.) {
            throw std::runtime_error("Invalid BALM window or voxel size");
        }
        std::vector<IMUST> poses(win_size);
        for (auto& pose : poses) {
            Eigen::Quaterniond q;
            if (!(input >> pose.p.x() >> pose.p.y() >> pose.p.z() >> q.x() >> q.y() >> q.z() >> q.w())
                || !pose.p.allFinite() || pose.p.cwiseAbs().maxCoeff() > 10000.
                || !q.coeffs().allFinite() || std::abs(q.norm() - 1.) > 1e-4) {
                throw std::runtime_error("Invalid BALM initial pose");
            }
            pose.R = q.normalized().toRotationMatrix();
        }
        const IMUST anchor = poses.front();
        VoxelMap map;
        for (int index = 0; index < win_size; ++index) {
            auto& pose = poses[index];
            pose.p = anchor.R.transpose() * (pose.p - anchor.p);
            pose.R = anchor.R.transpose() * pose.R;
            auto scan = load_scan(index);
            cut_voxel(map.entries, scan, pose, index);
        }
        eigen_value_array[2] = 1.0 / 9.0;
        VOX_HESS objective;
        for (auto& entry : map.entries) {
            entry.second->recut(win_size);
            entry.second->tras_opt(objective, win_size);
        }
        std::vector<int> support(win_size);
        for (const auto* plane : objective.plvec_voxels) {
            for (int index = 0; index < win_size; ++index) {
                support[index] += ((*plane)[index].N != 0);
            }
        }
        if (*std::min_element(support.begin(), support.end()) < 20) {
            throw std::runtime_error("Insufficient overlapping BALM planes");
        }
        double before, after;
        objective.evaluate_only_residual(poses, before);
        BALM2 optimizer;
        optimizer.damping_iter(poses, objective);
        objective.evaluate_only_residual(poses, after);
        if (!std::isfinite(before) || !std::isfinite(after) || after > before + 1e-8) {
            throw std::runtime_error("BALM did not produce a finite non-increasing plane residual");
        }

        for (const auto& pose : poses) {
            if (!pose.p.allFinite() || !pose.R.allFinite()) {
                throw std::runtime_error("BALM returned a non-finite pose");
            }
        }
        std::ofstream output("balm-native-poses.txt");
        output << std::setprecision(17) << objective.plvec_voxels.size() << " " << before << " " << after << "\n";
        for (const auto& pose : poses) {
            const Eigen::Vector3d p = anchor.R * pose.p + anchor.p;
            const Eigen::Quaterniond q(anchor.R * pose.R);
            output << p.x() << " " << p.y() << " " << p.z() << " "
                   << q.x() << " " << q.y() << " " << q.z() << " " << q.w() << "\n";
        }
        output.close();
        if (!output) {
            throw std::runtime_error("Could not write BALM poses");
        }
        return 0;
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}

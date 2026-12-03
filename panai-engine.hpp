#pragma once

#include "job-receipt.hpp"
#include <array>
#include <cstdint>
#include <string>
#include <vector>

namespace panai {

inline constexpr char engineName[] = "PanAI Physical World Engine";
inline constexpr char engineVersion[] = "0.5.0-preview.1";

enum class BooleanOperation { unite, intersect, subtract };

struct Mesh {
    std::vector<double> positions;
    std::vector<std::uint64_t> indices;
};

struct MeshResult {
    Mesh mesh;
    double volume;
    int genus;
};

using Voxel = std::array<int, 3>;

struct VolumeBatch {
    std::vector<float> values;
    std::vector<int> devices;
    std::vector<std::size_t> samplesPerDevice;
};

class Engine {
public:
    bim::Backend backendFor(bim::Job job) const;
    MeshResult meshBoolean(BooleanOperation operation, const Mesh& a, const Mesh& b) const;
    int cudaDeviceCount() const;
    std::vector<float> sampleNanoVdb(const std::string& path, const std::vector<Voxel>& coordinates) const;
    std::vector<float> sampleNanoVdb(const std::string& path, const std::vector<Voxel>& coordinates,
                                    int cudaDevice) const;
    VolumeBatch sampleNanoVdbBatch(const std::string& path, const std::vector<Voxel>& coordinates,
                                   std::vector<int> devices = {}) const;
    bim::ReceiptCheck validate(const bim::JobRequest& request, const bim::JobReceipt& receipt,
                               const std::vector<bim::AssetRef>& stored) const;
};

}

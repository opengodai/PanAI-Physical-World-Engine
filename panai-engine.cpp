#include "panai-engine.hpp"

#include <cmath>
#include <algorithm>
#include <future>
#include <numeric>
#include <stdexcept>

#ifdef PANAI_WITH_MANIFOLD
#include <manifold/manifold.h>
#endif

namespace panai {

#ifdef PANAI_WITH_NANOVDB
bool nanoCudaAvailable();
int nanoCudaDeviceCount();
std::vector<float> sampleNanoCuda(const std::string& path, const std::vector<Voxel>& coordinates,
                                 int cudaDevice);
#endif

bim::Backend Engine::backendFor(bim::Job job) const {
    bim::Capabilities available;
#ifdef PANAI_WITH_MANIFOLD
    available.cpuVerified = job == bim::Job::meshBoolean;
#endif
#ifdef PANAI_WITH_NANOVDB
    available.cudaVerified = job == bim::Job::sparseVolumeQuery && nanoCudaAvailable();
#endif
    return bim::selectBackend(job, available);
}

#ifdef PANAI_WITH_MANIFOLD
static manifold::Manifold toManifold(const Mesh& mesh) {
    if (mesh.positions.empty() || mesh.positions.size() % 3 ||
        mesh.indices.empty() || mesh.indices.size() % 3 ||
        !std::all_of(mesh.positions.begin(), mesh.positions.end(), [](double v) { return std::isfinite(v); }) ||
        !std::all_of(mesh.indices.begin(), mesh.indices.end(),
                     [&](auto i) { return i < mesh.positions.size() / 3; }))
        throw std::invalid_argument("invalid indexed triangle mesh");
    manifold::MeshGL64 input;
    input.numProp = 3;
    input.vertProperties = mesh.positions;
    input.triVerts = mesh.indices;
    const manifold::Manifold result(input);
    if (result.Status() != manifold::Manifold::Error::NoError || result.IsEmpty())
        throw std::invalid_argument("mesh must be closed, oriented and manifold");
    return result;
}
#endif

MeshResult Engine::meshBoolean(BooleanOperation operation, const Mesh& a, const Mesh& b) const {
#ifdef PANAI_WITH_MANIFOLD
    const auto left = toManifold(a), right = toManifold(b);
    manifold::OpType method;
    switch (operation) {
        case BooleanOperation::unite: method = manifold::OpType::Add; break;
        case BooleanOperation::intersect: method = manifold::OpType::Intersect; break;
        case BooleanOperation::subtract: method = manifold::OpType::Subtract; break;
        default: throw std::invalid_argument("unknown mesh Boolean operation");
    }
    const auto result = left.Boolean(right, method);
    if (result.Status() != manifold::Manifold::Error::NoError)
        throw std::runtime_error("Manifold Boolean failed");
    const auto output = result.GetMeshGL64();
    return {{output.vertProperties, output.triVerts}, result.Volume(), result.IsEmpty() ? 0 : result.Genus()};
#else
    (void)operation; (void)a; (void)b;
    throw std::runtime_error("Manifold backend not compiled");
#endif
}

int Engine::cudaDeviceCount() const {
#ifdef PANAI_WITH_NANOVDB
    return nanoCudaDeviceCount();
#else
    return 0;
#endif
}

std::vector<float> Engine::sampleNanoVdb(const std::string& path, const std::vector<Voxel>& coordinates) const {
    return sampleNanoVdb(path, coordinates, -1);
}

std::vector<float> Engine::sampleNanoVdb(const std::string& path, const std::vector<Voxel>& coordinates,
                                        int cudaDevice) const {
#ifdef PANAI_WITH_NANOVDB
    return sampleNanoCuda(path, coordinates, cudaDevice);
#else
    (void)path; (void)coordinates; (void)cudaDevice;
    throw std::runtime_error("NanoVDB CUDA backend not compiled");
#endif
}

VolumeBatch Engine::sampleNanoVdbBatch(const std::string& path, const std::vector<Voxel>& coordinates,
                                      std::vector<int> devices) const {
    if (coordinates.empty() || coordinates.size() > 1'000'000)
        throw std::invalid_argument("Expected between 1 and 1000000 sample coordinates");
    const int visible = cudaDeviceCount();
    if (visible == 0) throw std::runtime_error("No CUDA device available for volume sampling");
    if (devices.empty()) {
        devices.resize(visible);
        std::iota(devices.begin(), devices.end(), 0);
    }
    std::vector<bool> used(visible, false);
    for (int ordinal : devices) {
        if (ordinal < 0 || ordinal >= visible || used[ordinal])
            throw std::invalid_argument("Expected distinct visible CUDA device ordinals");
        used[ordinal] = true;
    }
    devices.resize(std::min(devices.size(), coordinates.size()));
    VolumeBatch result{{}, devices, {}};
    result.values.reserve(coordinates.size());
    std::vector<std::future<std::vector<float>>> work;
    const std::size_t base = coordinates.size() / devices.size();
    const std::size_t extra = coordinates.size() % devices.size();
    std::size_t begin = 0;
    for (std::size_t i = 0; i < devices.size(); ++i) {
        const auto end = begin + base + (i < extra ? 1 : 0);
        result.samplesPerDevice.push_back(end-begin);
        work.push_back(std::async(std::launch::async, [&, begin, end, device=devices[i]] {
            const std::vector<Voxel> slice(coordinates.begin()+begin, coordinates.begin()+end);
            return sampleNanoVdb(path, slice, device);
        }));
        begin = end;
    }
    for (auto& future : work) {
        const auto chunk = future.get();
        result.values.insert(result.values.end(), chunk.begin(), chunk.end());
    }
    return result;
}

bim::ReceiptCheck Engine::validate(const bim::JobRequest& request, const bim::JobReceipt& receipt,
                                  const std::vector<bim::AssetRef>& stored) const {
    return bim::validateReceipt(request, receipt, stored);
}

}

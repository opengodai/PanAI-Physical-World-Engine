#include "panai-engine.hpp"

#include <nanovdb/cuda/GridHandle.cuh>
#include <nanovdb/io/IO.h>
#include <algorithm>
#include <cmath>
#include <filesystem>
#include <memory>
#include <stdexcept>

namespace panai {
namespace {
void check(cudaError_t result, const char* step) {
    if (result != cudaSuccess)
        throw std::runtime_error(std::string(step) + ": " + cudaGetErrorString(result));
}

class ScopedDevice {
public:
    ScopedDevice(int requested, int count) {
        if (count == 0) throw std::runtime_error("CUDA device unavailable for NanoVDB");
        if (requested < -1 || requested >= count)
            throw std::invalid_argument("CUDA device is outside the visible ordinal range");
        check(cudaGetDevice(&previous_), "read current CUDA device");
        if (requested >= 0 && requested != previous_) {
            check(cudaSetDevice(requested), "select CUDA device");
            changed_ = true;
        }
    }

    ~ScopedDevice() {
        if (changed_) (void)cudaSetDevice(previous_);
    }

private:
    int previous_ = 0;
    bool changed_ = false;
};

__global__ void sample(const nanovdb::NanoGrid<float>* grid, const Voxel* coordinates, float* output, int count) {
    const int i = blockIdx.x * blockDim.x + threadIdx.x;
    if (i < count) {
        const auto& xyz = coordinates[i];
        output[i] = grid->getAccessor().getValue(nanovdb::Coord(xyz[0], xyz[1], xyz[2]));
    }
}
}

int nanoCudaDeviceCount() {
    int count = 0;
    return cudaGetDeviceCount(&count) == cudaSuccess ? count : 0;
}

bool nanoCudaAvailable() {
    return nanoCudaDeviceCount() > 0 && cudaFree(nullptr) == cudaSuccess;
}

std::vector<float> sampleNanoCuda(const std::string& path, const std::vector<Voxel>& coordinates,
                                 int cudaDevice) {
    const ScopedDevice selected(cudaDevice, nanoCudaDeviceCount());
    if (coordinates.empty() || coordinates.size() > 1'000'000)
        throw std::invalid_argument("expected between 1 and 1000000 sample coordinates");
    if (!std::filesystem::is_regular_file(path) || std::filesystem::file_size(path) > 64 * 1024 * 1024)
        throw std::invalid_argument("expected a local NanoVDB file of at most 64 MiB");
    const auto host = nanovdb::io::readGrid(path);
    if (!host.grid<float>()) throw std::invalid_argument("expected a NanoVDB float grid");
    const cudaStream_t stream = nullptr;
    auto deviceGrid = nanovdb::cuda::copyTo<nanovdb::cuda::Buffer<std::byte>>(host, stream);
    const auto* grid = deviceGrid.deviceGrid<float>();
    if (!grid) throw std::runtime_error("NanoVDB grid upload failed");

    Voxel* rawCoordinates = nullptr;
    const auto coordinateBytes = coordinates.size() * sizeof(Voxel);
    check(cudaMalloc(&rawCoordinates, coordinateBytes), "allocate CUDA coordinates");
    std::unique_ptr<Voxel, decltype(&cudaFree)> deviceCoordinates(rawCoordinates, &cudaFree);
    check(cudaMemcpy(deviceCoordinates.get(), coordinates.data(), coordinateBytes, cudaMemcpyHostToDevice),
          "upload CUDA coordinates");

    float* rawOutput = nullptr;
    std::vector<float> values(coordinates.size());
    const auto outputBytes = values.size() * sizeof(float);
    check(cudaMalloc(&rawOutput, outputBytes), "allocate CUDA samples");
    std::unique_ptr<float, decltype(&cudaFree)> output(rawOutput, &cudaFree);
    constexpr int blockSize = 128;
    const auto count = static_cast<int>(values.size());
    sample<<<(count + blockSize - 1) / blockSize, blockSize>>>(grid, deviceCoordinates.get(), output.get(), count);
    check(cudaGetLastError(), "launch CUDA sampling");
    check(cudaMemcpy(values.data(), output.get(), outputBytes, cudaMemcpyDeviceToHost), "read CUDA samples");
    if (!std::all_of(values.begin(), values.end(), [](float value) { return std::isfinite(value); }))
        throw std::runtime_error("NanoVDB returned non-finite samples");
    return values;
}

}

#include <ovphysx/ovphysx_attributes.h>
#include <ovphysx/ovphysx_config.h>
#include "ovstage_sample.h"
#include <cuda_runtime_api.h>
#include <charconv>
#include <cmath>
#include <filesystem>
#include <iostream>
#include <stdexcept>
#include <string_view>
#include <vector>

namespace {
void check(ovphysx_result_t result, const char* operation) {
    if (result.status != OVPHYSX_API_SUCCESS)
        throw std::runtime_error(std::string(operation) + " failed");
}

void checkCuda(cudaError_t result) {
    if (result != cudaSuccess) throw std::runtime_error(cudaGetErrorString(result));
}

int integer(std::string_view input, int minimum, int maximum) {
    int value = 0;
    const auto result = std::from_chars(input.data(), input.data() + input.size(), value);
    if (result.ec != std::errc{} || result.ptr != input.data() + input.size() ||
        value < minimum || value > maximum)
        throw std::invalid_argument("Integer argument outside supported range");
    return value;
}

struct Simulation {
    bool initialized = false;
    ovphysx_instance_handle_t handle = 0;
    ovphysx_sample_stage_attachment_t scene{};

    ~Simulation() {
        if (scene.stage) ovphysx_sample_destroy_stage(handle, &scene);
        if (handle && ovphysx_destroy_instance(handle).status == OVPHYSX_API_SUCCESS && scene.stage)
            ovphysx_sample_destroy_stage(0, &scene);
        if (initialized) ovphysx_shutdown();
    }

    void wait(ovphysx_enqueue_result_t task, const char* operation) const {
        check(ovphysx_sample_complete_task(handle, task), operation);
    }
};

struct PositionRead {
    const Simulation& runtime;
    ovphysx_query_handle_t query = 0;
    ovphysx_read_handle_t read = 0;

    ~PositionRead() {
        if (read) ovphysx_sample_complete_task(runtime.handle, ovphysx_release_read(runtime.handle, read));
        if (query) ovphysx_sample_complete_task(runtime.handle, ovphysx_release_query(runtime.handle, query));
    }
};

struct Summary {
    std::size_t count = 0;
    double z = 0;
};

Summary positions(const Simulation& simulation, int device) {
    const auto handle = simulation.handle;
    PositionRead session{simulation};
    simulation.wait(ovphysx_query(handle, OVPHYSX_QUERY_TARGET_RIGID_BODY, OVPHYSX_SCOPE_ALL,
                                 &session.query, nullptr), "query rigid bodies");
    ovx_token_or_string_t attribute{};
    constexpr char name[] = OVPHYSX_ATTR_POSITION;
    attribute.token = OVX_INVALID_TOKEN;
    attribute.string = {name, sizeof(name) - 1};
    simulation.wait(ovphysx_read(handle, session.query, &attribute, 1, {}, &session.read, nullptr),
                    "read rigid body positions");

    Summary summary;
    for (;;) {
        const ovstage_read_group_t* group = nullptr;
        simulation.wait(ovphysx_fetch_read_next(handle, session.read, &group), "fetch positions");
        if (!group) break;
        if (group->column_count != 1) throw std::runtime_error("Unexpected PhysX group");
        const auto& column = group->columns[0];
        if (column.is_array || column.is_delete ||
            column.data.tensor_count != 1 || !column.data.tensors)
            throw std::runtime_error("Unexpected PhysX position column");
        const auto& tensor = column.data.tensors[0];
        if (!tensor.data || tensor.device.device_type != kDLCUDA || tensor.device.device_id != device ||
            tensor.dtype.code != kDLFloat || tensor.dtype.bits != 32 || tensor.dtype.lanes != 3 ||
            tensor.ndim != 1 || !tensor.shape || tensor.shape[0] < 0 ||
            tensor.shape[0] > 1'000'000 || (tensor.strides && tensor.strides[0] != 1))
            throw std::runtime_error("Expected contiguous float3 positions on the requested CUDA device");
        if (column.data.cuda_sync.wait_event)
            checkCuda(cudaEventSynchronize(reinterpret_cast<cudaEvent_t>(column.data.cuda_sync.wait_event)));
        std::vector<float> xyz(static_cast<std::size_t>(tensor.shape[0]) * 3);
        const auto* bytes = static_cast<const unsigned char*>(tensor.data) + tensor.byte_offset;
        if (!xyz.empty())
            checkCuda(cudaMemcpy(xyz.data(), bytes, xyz.size() * sizeof(float), cudaMemcpyDeviceToHost));
        for (std::size_t i = 0; i < xyz.size(); i += 3) {
            if (!std::isfinite(xyz[i]) || !std::isfinite(xyz[i + 1]) || !std::isfinite(xyz[i + 2]))
                throw std::runtime_error("PhysX returned a non-finite position");
            summary.z += xyz[i + 2];
            ++summary.count;
        }
        simulation.wait(ovphysx_release_group(handle, session.read, group->read_group_id),
                        "release position group");
    }
    if (!summary.count) throw std::runtime_error("Scene has no readable CUDA rigid bodies");
    return summary;
}
}

int main(int argc, char** argv) {
    if (argc != 4) {
        std::cerr << "Usage: panai-physx-simulate SCENE.usda STEPS CUDA_DEVICE\n";
        return 64;
    }
    try {
        const int steps = integer(argv[2], 1, 10'000);
        int count = 0;
        checkCuda(cudaGetDeviceCount(&count));
        const int device = integer(argv[3], 0, count - 1);
        checkCuda(cudaSetDevice(device));

        const auto source = std::filesystem::canonical(argv[1]);
        if (!std::filesystem::is_regular_file(source)) throw std::invalid_argument("Expected a USD scene file");
        Simulation simulation;
        check(ovphysx_initialize(), "initialize PhysX");
        simulation.initialized = true;
        // OVPhysX 0.8 still exposes DirectGPU's suppressReadback through this
        // legacy Carbonite override. Queries and readback use the current API.
        auto config = ovphysx_config_entry_carbonite(OVPHYSX_LITERAL("/physics/suppressReadback"),
                                                    OVPHYSX_LITERAL("true"));
        ovphysx_create_args options = OVPHYSX_CREATE_ARGS_DEFAULT;
        const auto ordinal = std::to_string(device);
        options.active_cuda_gpus = ovphysx_cstr(ordinal.c_str());
        options.config_entries = &config;
        options.config_entry_count = 1;
        check(ovphysx_create_instance_with_args(&options, &simulation.handle), "create PhysX instance");
        if (!ovphysx_sample_attach_usd_with_ovstage(simulation.handle, source.c_str(), &simulation.scene))
            throw std::runtime_error("Could not attach the USD physics scene");
        check(ovphysx_warmup(simulation.handle), "warm up PhysX");

        const auto initial = positions(simulation, device);
        for (int step = 0; step < steps; ++step)
            check(ovphysx_step_sync(simulation.handle, 1.f / 60.f), "step PhysX");
        const auto final = positions(simulation, device);
        if (initial.count != final.count) throw std::runtime_error("Rigid body count changed during simulation");
        std::cout << "{\"backend\":\"cuda\",\"cudaDevice\":" << device << ",\"steps\":" << steps
                  << ",\"bodies\":" << final.count << ",\"initialMeanZ\":" << initial.z / initial.count
                  << ",\"finalMeanZ\":" << final.z / final.count << "}\n";
        return 0;
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 65;
    }
}

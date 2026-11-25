#include <ovphysx/ovphysx_attributes.h>
#include <ovphysx/ovphysx_config.h>
#include "ovstage_sample.h"
#include <cuda_runtime_api.h>
#include <ovx/path_dictionary/path_dictionary.h>
#include <panai/staged-file.hpp>
#include <algorithm>
#include <cstring>
#include <fstream>
#include <iomanip>
#include <optional>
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

class JointDrive {
public:
    JointDrive(const Simulation& simulation, int device, const std::string& path)
        : simulation_(simulation), device_(device), selection_{simulation} {
        auto* dict = ovstage_get_path_dictionary(simulation.scene.stage);
        const ovx_string_t name{path.data(), path.size()};
        ovx_primpath_t prim{};
        if (!dict || path.empty() || path.front() != '/' ||
            path_dictionary_create_paths_from_strings(dict, &name, 1, &prim).status != OVX_API_SUCCESS)
            throw std::invalid_argument("Expected an absolute articulation joint prim path");
        ovphysx_query_selection_t only{};
        only.prim_paths = &prim;
        only.prim_paths_count = 1;
        ovstage_query_result_t summary{};
        simulation_.wait(ovphysx_query_selection(simulation.handle, OVPHYSX_QUERY_TARGET_ARTICULATION_JOINT,
                                                 &only, &selection_.query, &summary), "select joint");
        if (summary.total_prim_count != 1) throw std::invalid_argument("Expected one selected articulation joint");
    }

    std::vector<float> read(const char* name, int lanes, bool cuda) const {
        PositionRead session{simulation_};
        const auto attr = attribute(name);
        const auto h = simulation_.handle;
        simulation_.wait(ovphysx_read(h, selection_.query, &attr, 1, {}, &session.read, nullptr), "read joint");
        const ovstage_read_group_t* group = nullptr;
        simulation_.wait(ovphysx_fetch_read_next(h, session.read, &group), "fetch joint");
        if (!group || group->column_count != 1 || group->columns[0].is_array || group->columns[0].is_delete)
            throw std::runtime_error("Expected one readable joint column");
        const auto& data = group->columns[0].data;
        const auto& tensor = singleRow(data, lanes, cuda);
        std::vector<float> result(lanes);
        const auto* bytes = static_cast<const unsigned char*>(tensor.data) + tensor.byte_offset;
        if (cuda) checkCuda(cudaMemcpy(result.data(), bytes, result.size()*sizeof(float), cudaMemcpyDeviceToHost));
        else std::memcpy(result.data(), bytes, result.size()*sizeof(float));
        simulation_.wait(ovphysx_release_group(h, session.read, group->read_group_id), "release joint column");
        simulation_.wait(ovphysx_fetch_read_next(h, session.read, &group), "complete joint column");
        if (group) throw std::invalid_argument("Expected a single-DOF joint");
        return result;
    }

    void target(float requested) const {
        const auto limits = read(OVPHYSX_ATTR_JOINT_LIMIT, 2, false);
        if (std::isnan(limits[0]) || std::isnan(limits[1]) ||
            (limits[0] <= limits[1] && (requested < limits[0] || requested > limits[1])))
            throw std::invalid_argument("Target exceeds the authored joint limits");
        const auto attr = attribute(OVPHYSX_ATTR_JOINT_POSITION_TARGET);
        const auto h = simulation_.handle;
        struct Writer {
            ovphysx_instance_handle_t instance;
            ovphysx_write_handle_t session = 0;
            ~Writer() {
                if (session) ovphysx_sample_complete_task(instance, ovphysx_release_write(instance, session));
            }
        } writer{h};
        simulation_.wait(ovphysx_write(h, selection_.query, &attr, 1, &writer.session, nullptr), "open joint target");
        ovphysx_fetched_write_group_t fetch{};
        simulation_.wait(ovphysx_fetch_write_next(h, writer.session, &fetch), "fetch joint target");
        if (!fetch.group) throw std::runtime_error("Missing writable joint target");
        const auto& tensor = singleRow(fetch.group->data, 1, true);
        auto* bytes = static_cast<unsigned char*>(tensor.data) + tensor.byte_offset;
        checkCuda(cudaMemcpy(bytes, &requested, sizeof(float), cudaMemcpyHostToDevice));
        checkCuda(cudaStreamSynchronize(nullptr));
        simulation_.wait(ovphysx_commit_group(h, writer.session, fetch.group, {}), "commit joint target");
        simulation_.wait(ovphysx_fetch_write_next(h, writer.session, &fetch), "complete joint target");
        if (fetch.group) throw std::invalid_argument("Expected one writable joint group");
    }
private:
    static ovx_token_or_string_t attribute(const char* name) {
        ovx_token_or_string_t attr{};
        attr.token = OVX_INVALID_TOKEN;
        attr.string = {name, std::strlen(name)};
        return attr;
    }
    const DLTensor& singleRow(const ovstage_data_t& data, int lanes, bool cuda) const {
        if (data.tensor_count != 1 || !data.tensors) throw std::runtime_error("Missing joint state tensor");
        const auto& tensor = data.tensors[0];
        if (!tensor.data || tensor.ndim != 1 || !tensor.shape || tensor.shape[0] != 1 ||
            tensor.dtype.code != kDLFloat || tensor.dtype.bits != 32 || tensor.dtype.lanes != lanes ||
            (cuda ? tensor.device.device_type != kDLCUDA || tensor.device.device_id != device_
                  : tensor.device.device_type != kDLCPU))
            throw std::runtime_error("Expected a single-DOF tensor on the specified device");
        if (cuda && data.cuda_sync.wait_event)
            checkCuda(cudaEventSynchronize(reinterpret_cast<cudaEvent_t>(data.cuda_sync.wait_event)));
        return tensor;
    }
    const Simulation& simulation_;
    int device_;
    PositionRead selection_;
};

Summary positions(const Simulation& simulation, int device, bool links) {
    const auto handle = simulation.handle;
    PositionRead session{simulation};
    const auto type = links ? OVPHYSX_QUERY_TARGET_ARTICULATION_LINK : OVPHYSX_QUERY_TARGET_RIGID_BODY;
    simulation.wait(ovphysx_query(handle, type, OVPHYSX_SCOPE_ALL,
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
    if ((argc != 4 && argc != 8) || (argc == 8 && std::string_view(argv[4]) != "--joint")) {
        std::cerr << "Usage: panai-physx-simulate SCENE.usda STEPS CUDA_DEVICE [--joint PRIM TARGET TRACE.csv]\n";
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
        options.config_entries = &config;
        options.config_entry_count = 1;
        check(ovphysx_create_instance_with_args(&options, &simulation.handle), "create PhysX instance");
        check(ovphysx_set_config(simulation.handle, OVPHYSX_CONFIG_ACTIVE_CUDA_GPUS,
                                 ovphysx_config_value_string(ovphysx_cstr(ordinal.c_str()))), "select PhysX GPU");
        if (!ovphysx_sample_attach_usd_with_ovstage(simulation.handle, source.c_str(), &simulation.scene))
            throw std::runtime_error("Could not attach the USD physics scene");
        check(ovphysx_warmup(simulation.handle), "warm up PhysX");

        std::optional<JointDrive> joint;
        std::optional<panai::StagedFile> trace;
        std::ofstream data;
        float requested = 0;
        float initialJoint = 0;
        float finalJoint = 0;
        if (argc == 8) {
            std::size_t end;
            const std::string text(argv[6]);
            requested = std::stof(text, &end);
            if (end != text.size() || !std::isfinite(requested)) throw std::invalid_argument("Invalid joint target");
            joint.emplace(simulation, device, argv[5]);
            initialJoint = joint->read(OVPHYSX_ATTR_JOINT_POSITION, 1, true)[0];
            if (!std::isfinite(initialJoint)) throw std::runtime_error("Invalid initial joint position");
            joint->target(requested);
            const float actual = joint->read(OVPHYSX_ATTR_JOINT_POSITION_TARGET, 1, true)[0];
            if (!std::isfinite(actual) || std::abs(actual-requested) > 1e-4 * std::max(1.f,std::abs(requested)))
                throw std::runtime_error("CUDA joint target readback failed");
            trace.emplace(argv[7]);
            data.open(trace->path());
            data.exceptions(std::ios::badbit | std::ios::failbit);
            data << std::setprecision(9) << "step,time_s,target,position,velocity\n";
        }
        const auto initial = positions(simulation, device, joint.has_value());
        for (int step = 1; step <= steps; ++step) {
            check(ovphysx_step_sync(simulation.handle, 1.f / 60.f), "step PhysX");
            if (joint) {
                finalJoint = joint->read(OVPHYSX_ATTR_JOINT_POSITION, 1, true)[0];
                const float velocity = joint->read(OVPHYSX_ATTR_JOINT_VELOCITY, 1, true)[0];
                if (!std::isfinite(finalJoint) || !std::isfinite(velocity))
                    throw std::runtime_error("Invalid simulated joint state");
                data << step << ',' << step/60. << ',' << requested << ',' << finalJoint << ',' << velocity << '\n';
            }
        }
        const auto final = positions(simulation, device, joint.has_value());
        if (initial.count != final.count) throw std::runtime_error("Rigid body count changed during simulation");
        if (joint) { data.close(); trace->publish(); }
        std::cout << "{\"backend\":\"cuda\",\"cudaDevice\":" << device << ",\"steps\":" << steps
                  << ",\"bodies\":" << final.count << ",\"initialMeanZ\":" << initial.z / initial.count
                  << ",\"finalMeanZ\":" << final.z / final.count;
        if (joint) std::cout << ",\"target\":" << requested << ",\"initialJointPosition\":" << initialJoint
                             << ",\"finalJointPosition\":" << finalJoint;
        std::cout << "}\n";
        return 0;
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 65;
    }
}

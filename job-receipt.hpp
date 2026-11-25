#pragma once

#include "compute-policy.hpp"
#include <algorithm>
#include <string>
#include <vector>

namespace bim {

enum class AssetKind {
    ifcModel, cadBrep, projectRevision, geoPointCloud, photos,
    reconstructedScene, previewMesh, analysisResults, toolpath,
    xrScene, robotTrajectory, simulationTrace,
};

struct AssetRef {
    std::string id;
    std::string revision;
    std::string sha256;
    AssetKind kind;
};

inline bool sameRevision(const AssetRef& a, const AssetRef& b) {
    return a.id == b.id && a.revision == b.revision;
}

inline bool operator==(const AssetRef& a, const AssetRef& b) {
    return sameRevision(a, b) && a.sha256 == b.sha256 && a.kind == b.kind;
}

struct JobBinding {
    std::string project;
    std::string jobId;
    Job operation;
    std::string sceneRevision;
    std::string coordinateRevision;
    std::string parametersSha256;
    std::vector<AssetRef> inputs;
};

inline bool operator==(const JobBinding& a, const JobBinding& b) {
    return a.project == b.project && a.jobId == b.jobId && a.operation == b.operation &&
           a.sceneRevision == b.sceneRevision && a.coordinateRevision == b.coordinateRevision &&
           a.parametersSha256 == b.parametersSha256 && a.inputs == b.inputs;
}

struct JobRequest {
    JobBinding binding;
    Backend backend;
    std::vector<AssetKind> expectedOutputs;
};

struct JobReceipt {
    JobBinding binding;
    Backend backend;
    std::string engineVersion;
    std::string device;
    std::vector<AssetRef> outputs;
};

enum class ReceiptCheck { accepted, invalidRequest, mismatchedBinding, unexpectedBackend,
                          missingRuntime, invalidOutputs, outputReadbackMismatch };

inline bool sha256(const std::string& value) {
    return value.size() == 64 && std::all_of(value.begin(), value.end(), [](char ch) {
        return (ch >= '0' && ch <= '9') || (ch >= 'a' && ch <= 'f');
    });
}

inline bool validAsset(const AssetRef& asset) {
    return !asset.id.empty() && !asset.revision.empty() && sha256(asset.sha256);
}

// persistedOutputs is supplied by storage after reading each output's bytes and metadata.
inline ReceiptCheck validateReceipt(const JobRequest& request, const JobReceipt& receipt,
                                    const std::vector<AssetRef>& persistedOutputs) {
    const auto& input = request.binding;
    if (input.project.empty() || input.jobId.empty() || input.sceneRevision.empty() ||
        input.coordinateRevision.empty() || !sha256(input.parametersSha256) || input.inputs.empty() ||
        !std::all_of(input.inputs.begin(), input.inputs.end(), validAsset) ||
        request.backend == Backend::unavailable || request.expectedOutputs.empty())
        return ReceiptCheck::invalidRequest;
    if (!(input == receipt.binding)) return ReceiptCheck::mismatchedBinding;
    if (request.backend != receipt.backend) return ReceiptCheck::unexpectedBackend;
    if (receipt.engineVersion.empty() || (receipt.backend == Backend::cuda && receipt.device.empty()))
        return ReceiptCheck::missingRuntime;
    if (receipt.outputs.size() != request.expectedOutputs.size()) return ReceiptCheck::invalidOutputs;
    for (std::size_t i = 0; i < receipt.outputs.size(); ++i) {
        const auto& output = receipt.outputs[i];
        const auto matches = [&](const AssetRef& candidate) { return sameRevision(output, candidate); };
        if (!validAsset(output) || output.kind != request.expectedOutputs[i] ||
            std::any_of(input.inputs.begin(), input.inputs.end(), matches) ||
            std::any_of(receipt.outputs.begin(), receipt.outputs.begin() + i, matches))
            return ReceiptCheck::invalidOutputs;
    }
    if (persistedOutputs != receipt.outputs) return ReceiptCheck::outputReadbackMismatch;
    return ReceiptCheck::accepted;
}

}

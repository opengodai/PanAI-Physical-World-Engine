#include "job-receipt.hpp"
#include <iostream>

using namespace bim;

int main() {
    const std::string sourceHash(64, 'a'), outputHash(64, 'b');
    const AssetRef source{"building", "r1", sourceHash, AssetKind::cadBrep};
    const AssetRef output{"analysis", "r1", outputHash, AssetKind::analysisResults};
    const JobRequest request{
        {"project", "job-1", Job::finiteElementSolve, "scene-r3", "coordinates-r2", sourceHash, {source}},
        Backend::cuda, {AssetKind::analysisResults},
    };
    const JobReceipt receipt{request.binding, Backend::cuda, "solver-1.0", "device-1", {output}};
    const auto check = [&](const JobReceipt& candidate, ReceiptCheck expected,
                           const std::vector<AssetRef>& observed) {
        return validateReceipt(request, candidate, observed) == expected;
    };
    if (!check(receipt, ReceiptCheck::accepted, {output})) return 1;
    auto changed = receipt;
    changed.binding.sceneRevision = "scene-r2";
    if (!check(changed, ReceiptCheck::mismatchedBinding, {output})) return 2;
    changed = receipt;
    changed.binding.coordinateRevision = "coordinates-r1";
    if (!check(changed, ReceiptCheck::mismatchedBinding, {output})) return 3;
    changed = receipt;
    changed.backend = Backend::cpu;
    if (!check(changed, ReceiptCheck::unexpectedBackend, {output})) return 4;
    changed = receipt;
    changed.device.clear();
    if (!check(changed, ReceiptCheck::missingRuntime, {output})) return 5;
    changed = receipt;
    changed.outputs[0].kind = AssetKind::previewMesh;
    if (!check(changed, ReceiptCheck::invalidOutputs, changed.outputs)) return 6;
    changed = receipt;
    changed.outputs[0] = {source.id, source.revision, outputHash, AssetKind::analysisResults};
    if (!check(changed, ReceiptCheck::invalidOutputs, changed.outputs)) return 7;
    auto corrupt = output;
    corrupt.sha256 = sourceHash;
    if (!check(receipt, ReceiptCheck::outputReadbackMismatch, {corrupt})) return 8;
    changed = receipt;
    changed.binding.project = "different-project";
    if (!check(changed, ReceiptCheck::mismatchedBinding, {output})) return 9;
    changed = receipt;
    changed.binding.inputs[0].sha256 = outputHash;
    if (!check(changed, ReceiptCheck::mismatchedBinding, {output})) return 10;
    const JobRequest camRequest{
        {"project", "job-2", Job::camToolpath, "scene-r3", "coordinates-r2", sourceHash, {source}},
        Backend::cpu, {AssetKind::toolpath},
    };
    const AssetRef toolpath{"path", "r5", outputHash, AssetKind::toolpath};
    const JobReceipt camReceipt{camRequest.binding, Backend::cpu, "cam-1.0", "", {toolpath}};
    if (validateReceipt(camRequest, camReceipt, {toolpath}) != ReceiptCheck::accepted) return 11;
    std::cout << "11 shared job receipt cases passed\n";
}

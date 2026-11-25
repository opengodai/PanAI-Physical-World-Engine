#pragma once

namespace bim {

enum class Job {
    ifcAuthoring, brepBoolean, meshBoolean, usdComposition,
    pointRegistration, sparseVolumeQuery, photoFeatures, photoMatching,
    photoDenseStereo, physicalSimulation,
    cadAuthoring, finiteElementSolve, camToolpath, plmPublish, xrScenePackage,
    robotMotionPlan,
};

enum class Backend { cpu, cuda, unavailable };
enum class CpuFallback { disallowed, allowed };

struct Capabilities {
    bool cpuVerified = false;
    bool cudaVerified = false;
};

constexpr Backend selectBackend(Job job, Capabilities available,
                                CpuFallback fallback = CpuFallback::disallowed) {
    switch (job) {
        case Job::ifcAuthoring:
        case Job::brepBoolean:
        case Job::meshBoolean:
        case Job::usdComposition:
        case Job::cadAuthoring:
        case Job::camToolpath:
        case Job::plmPublish:
        case Job::xrScenePackage:
        case Job::robotMotionPlan:
            return available.cpuVerified ? Backend::cpu : Backend::unavailable;
        case Job::sparseVolumeQuery:
        case Job::photoDenseStereo:
        case Job::physicalSimulation:
            return available.cudaVerified ? Backend::cuda : Backend::unavailable;
        case Job::pointRegistration:
        case Job::photoFeatures:
        case Job::photoMatching:
        case Job::finiteElementSolve:
            if (available.cudaVerified) return Backend::cuda;
            return available.cpuVerified && fallback == CpuFallback::allowed
                ? Backend::cpu : Backend::unavailable;
    }
    return Backend::unavailable;
}

}

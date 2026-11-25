#include "compute-policy.hpp"
#include <iostream>

using namespace bim;

static_assert(selectBackend(Job::ifcAuthoring, {true, true}) == Backend::cpu);
static_assert(selectBackend(Job::brepBoolean, {false, true}) == Backend::unavailable);
static_assert(selectBackend(Job::meshBoolean, {true, false}) == Backend::cpu);
static_assert(selectBackend(Job::pointRegistration, {true, true}) == Backend::cuda);
static_assert(selectBackend(Job::photoFeatures, {true, true}) == Backend::cuda);
static_assert(selectBackend(Job::photoMatching, {true, false}) == Backend::unavailable);
static_assert(selectBackend(Job::photoMatching, {true, false}, CpuFallback::allowed) == Backend::cpu);
static_assert(selectBackend(Job::photoDenseStereo, {true, false}, CpuFallback::allowed) == Backend::unavailable);
static_assert(selectBackend(Job::sparseVolumeQuery, {false, true}) == Backend::cuda);
static_assert(selectBackend(Job::physicalSimulation, {true, false}) == Backend::unavailable);
static_assert(selectBackend(Job::finiteElementSolve, {true, true}) == Backend::cuda);
static_assert(selectBackend(Job::finiteElementSolve, {true, false}) == Backend::unavailable);
static_assert(selectBackend(Job::camToolpath, {true, true}) == Backend::cpu);
static_assert(selectBackend(Job::robotMotionPlan, {true, true}) == Backend::cpu);

int main() {
    std::cout << "CUDA-first backend policy checks passed\n";
}

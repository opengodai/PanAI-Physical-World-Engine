#ifndef PANAI_THERMAL_EXCHANGE_H
#define PANAI_THERMAL_EXCHANGE_H
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#define PANAI_THERMAL_NOEXCEPT noexcept
#else
#define PANAI_THERMAL_NOEXCEPT
#endif

/* Explicit SI units, ordered as a stable five-double C ABI. */
typedef struct PanAIThermalSegment {
    double duration_s;
    double initial_w;
    double slope_w_per_s;
    double decay_per_s;
    double available_w;
} PanAIThermalSegment;

/* Caller owns the buffers. One joule result per input segment, same order.
 * Return 0 on success; 1 invalid input; 2 worker/device failure;
 * 3 non-finite output. A nonzero result must not be committed.
 */
int panai_thermal_exchange_cpu(const PanAIThermalSegment* segments, size_t count,
                               double* output, unsigned workers) PANAI_THERMAL_NOEXCEPT;
/* Symbol is provided by builds with PANAI_BUILD_THERMAL_CUDA enabled. */
int panai_thermal_exchange_cuda(const PanAIThermalSegment* segments, size_t count,
                                double* output, unsigned reserved) PANAI_THERMAL_NOEXCEPT;

/* Implicit, conservative lumped thermal network for civil energy models.
 * Temperature in K, capacities J/K, conductances W/K, power W, time s.
 * Node indices are zero-based. A nonzero return leaves the caller output
 * uncommitted. Status 4 denotes failure to meet the linear residual bound.
 */
typedef struct PanAIThermalNode {
    double capacity_j_per_k;
    double temperature_k;
    double ambient_k;
    double ambient_w_per_k;
    double input_w;
} PanAIThermalNode;
typedef struct PanAIThermalEdge {
    uint32_t source;
    uint32_t target;
    double conductance_w_per_k;
} PanAIThermalEdge;
int panai_thermal_network_step(const PanAIThermalNode* nodes, size_t node_count,
                               const PanAIThermalEdge* edges, size_t edge_count,
                               double dt_s, double* temperature_k,
                               double* maximum_residual_w) PANAI_THERMAL_NOEXCEPT;

#ifdef __cplusplus
}
#endif
#undef PANAI_THERMAL_NOEXCEPT
#endif

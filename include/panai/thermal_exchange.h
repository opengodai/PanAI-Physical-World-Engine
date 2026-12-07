#ifndef PANAI_THERMAL_EXCHANGE_H
#define PANAI_THERMAL_EXCHANGE_H
#include <stddef.h>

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

#ifdef __cplusplus
}
#endif
#undef PANAI_THERMAL_NOEXCEPT
#endif

#pragma once

#include <cmath>
#include "panai/thermal_exchange.h"

#if defined(__CUDACC__)
#define PANAI_THERMAL_HD __host__ __device__
#else
#define PANAI_THERMAL_HD
#endif

namespace panai::thermal {
// A typed exchange segment in SI units. The outer world clock and stable
// asset IDs remain owned by the existing coupling/workbench interface.
using Segment = PanAIThermalSegment;
static_assert(sizeof(Segment)==5*sizeof(double),"Thermal exchange ABI layout");

PANAI_THERMAL_HD inline double delta(double t, double decay) {
    return decay ? -::expm1(-decay*t)/decay : t;
}
PANAI_THERMAL_HD inline double integrated(double t, double decay) {
    const double x=decay*t;
    if (x<.001)
        return t*t*(.5-x/6+x*x/24-x*x*x/120);
    return (t-delta(t,decay))/decay;
}
PANAI_THERMAL_HD inline double watts(const Segment& s, double t) {
    return s.initial_w+s.slope_w_per_s*delta(t,s.decay_per_s);
}
PANAI_THERMAL_HD inline double joules(const Segment& s, double t) {
    return s.initial_w*t+s.slope_w_per_s*integrated(t,s.decay_per_s);
}
PANAI_THERMAL_HD inline double delivered(const Segment& s) {
    if (s.available_w==0.) return 0.;
    const double end=watts(s,s.duration_s);
    const double lo_power=s.initial_w<end?s.initial_w:end;
    const double hi_power=s.initial_w>end?s.initial_w:end;
    if (lo_power>=s.available_w) return s.available_w*s.duration_s;
    if (hi_power<=s.available_w) {
        const double result=joules(s,s.duration_s);
        return result>0.?result:0.;
    }
    const bool rising=s.slope_w_per_s>0.;
    double low=0., high=s.duration_s;
    // Preserve the independently tested Python reference's crossing rule.
    for (int i=0;i<48;++i) {
        const double middle=(low+high)/2.;
        if ((watts(s,middle)<s.available_w)==rising) low=middle;
        else high=middle;
    }
    const double crossing=(low+high)/2., tail=s.duration_s-crossing;
    if (rising) return joules(s,crossing)+s.available_w*tail;
    const Segment remainder{tail,watts(s,crossing),
        s.slope_w_per_s*::exp(-crossing*s.decay_per_s),
        s.decay_per_s,s.available_w};
    return s.available_w*crossing+joules(remainder,tail);
}

inline bool valid(const Segment& s) {
    return std::isfinite(s.duration_s) && s.duration_s>0. && s.duration_s<=921600.
        && std::isfinite(s.initial_w) && s.initial_w>=-1e-6 && s.initial_w<=1e9
        && std::isfinite(s.slope_w_per_s) && std::abs(s.slope_w_per_s)<=1e24
        && std::isfinite(s.decay_per_s) && s.decay_per_s>=0. && s.decay_per_s<=1e9
        && std::isfinite(s.available_w) && s.available_w>=0. && s.available_w<=1e8*(1.+1e-9)
        && std::isfinite(watts(s,s.duration_s))
        && watts(s,s.duration_s)>=-1e-6 && watts(s,s.duration_s)<=1e9;
}
} // namespace panai::thermal
#undef PANAI_THERMAL_HD

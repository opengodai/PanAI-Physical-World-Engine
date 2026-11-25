#pragma once
#include <cmath>
#include <initializer_list>
#include <stdexcept>

namespace panai::casting {
struct FeedDimensions {
    double castingModulusMm, gateAreaMm2, gateDiameterMm, riserModulusMm, riserDiameterMm, riserHeightMm;
};

// Cylinder side and outer end cool; the end attached to the casting is excluded.
inline FeedDimensions sizeFeeds(double volumeMm3, double coolingAreaMm2, double fillSeconds,
                                double gateVelocityMps, double modulusRatio, double heightOverDiameter) {
    for (double x : {volumeMm3, coolingAreaMm2, fillSeconds, gateVelocityMps, modulusRatio, heightOverDiameter})
        if (!std::isfinite(x) || x <= 0) throw std::invalid_argument("Expected finite positive sizing inputs");
    if (modulusRatio <= 1.) throw std::invalid_argument("Feeder modulus must exceed casting modulus");
    const double modulus = volumeMm3 / coolingAreaMm2;
    const double area = volumeMm3 / (fillSeconds * gateVelocityMps * 1000.);
    const double diameter = modulusRatio * modulus * (4. + 1./heightOverDiameter);
    FeedDimensions result{modulus, area, std::sqrt(4.*area/std::acos(-1.)), modulusRatio*modulus,
                          diameter, heightOverDiameter*diameter};
    for (double x : {result.castingModulusMm, result.gateAreaMm2, result.gateDiameterMm,
                     result.riserModulusMm, result.riserDiameterMm, result.riserHeightMm})
        if (!std::isfinite(x) || x <= 0.) throw std::invalid_argument("Feed dimensions out of range");
    return result;
}

inline double measuredPorosity(double inspectedVolumeMm3, double poreVolumeMm3) {
    if (!std::isfinite(inspectedVolumeMm3) || inspectedVolumeMm3 <= 0 ||
        !(poreVolumeMm3 >= 0 && poreVolumeMm3 <= inspectedVolumeMm3))
        throw std::invalid_argument("Pore volume must fit a finite positive inspected volume");
    return poreVolumeMm3/inspectedVolumeMm3;
}
}

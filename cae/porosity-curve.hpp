#pragma once
#include <algorithm>
#include <cmath>
#include <fstream>
#include <sstream>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

namespace panai::casting {
class PorosityCurve {
public:
    explicit PorosityCurve(const std::string& file) {
        std::ifstream input(file);
        std::string line;
        if (!std::getline(input,line) || trimCR(line) != "niyama_sqrt_Ks_per_m,porosity_fraction")
            throw std::invalid_argument("Expected a Niyama/volumetric porosity calibration CSV");
        while (std::getline(input,line)) {
            std::istringstream row(line);
            double x, y;
            char comma;
            if (!(row >> x >> comma >> y) || comma != ',' || !std::isfinite(x) || x < 0. ||
                !(0. <= y && y <= 1.) || (!points.empty() && (x <= points.back().first || y > points.back().second)))
                throw std::invalid_argument("Curve needs increasing Niyama and non-increasing pore fractions in [0,1]");
            row >> std::ws;
            if (!row.eof()) throw std::invalid_argument("Unexpected porosity curve column");
            points.emplace_back(x,y);
        }
        if (!input.eof() || points.size() < 2) throw std::invalid_argument("Incomplete porosity calibration");
    }
    double operator()(double x) const {
        if (x < points.front().first || x > points.back().first) return -1.;
        auto hi = std::lower_bound(points.begin(), points.end(), x,
                                   [](const auto& p, double value) { return p.first < value; });
        if (hi->first == x) return hi->second;
        const auto lo = hi-1;
        return lo->second + (hi->second-lo->second)*(x-lo->first)/(hi->first-lo->first);
    }
private:
    static const std::string& trimCR(std::string& line) {
        if (!line.empty() && line.back() == '\r') line.pop_back();
        return line;
    }
    std::vector<std::pair<double,double>> points;
};
}

#pragma once

#include "motion-csv.hpp"

#include <algorithm>
#include <limits>

namespace panai::cam {
struct Move {
    std::size_t id, segment;
    std::string phase;
    double start, end;
    Point from, to;
    double length, peak, accel, ramp, cruise;

    bool feeds() const { return phase == "cut" || phase == "plunge"; }

    double timeAt(double fraction) const {
        if (fraction == 0) return start;
        if (fraction == 1) return end;
        const double distance = fraction * length;
        const double rampDistance = peak * ramp / 2;
        if (distance <= rampDistance) return start + std::sqrt(2 * distance / accel);
        const double remaining = length - distance;
        if (remaining <= rampDistance) return end - std::sqrt(2 * remaining / accel);
        return start + ramp + (distance - rampDistance) / peak;
    }
};

class MotionReader {
public:
    explicit MotionReader(const std::filesystem::path& path) : input(openCsv(path, motionHeader, 1'073'741'824)) {}

    bool next(Move& move) {
        std::string line;
        if (!readLine(input, line, 1024)) return false;
        const auto row = fields<15>(line);
        auto coordinate = [&](std::size_t i) { return boundedNumber(row[i], -1e6, 1e6); };
        move = {positiveIndex(row[0]), positiveIndex(row[1]), row[2],
                boundedNumber(row[3], 0, 1e15), boundedNumber(row[4], 0, 1e15),
                {coordinate(5), coordinate(6), coordinate(7)}, {coordinate(8), coordinate(9), coordinate(10)}, 0.,
                boundedNumber(row[11], 0, 1e6), boundedNumber(row[12], 0, 1e7),
                boundedNumber(row[13], 0, 1e15), boundedNumber(row[14], 0, 1e15)};
        const auto& a = move.from;
        const auto& b = move.to;
        const bool vertical = a[0] == b[0] && a[1] == b[1];
        if (move.end <= move.start || a == b ||
            !(move.phase == "cut" || (move.phase == "plunge" && vertical && a[2] > b[2]) ||
              (move.phase == "retract" && vertical && a[2] < b[2]) ||
              (move.phase == "traverse" && a[2] == b[2])))
            throw std::invalid_argument("Invalid milling phase, duration or coordinates");
        move.length = std::hypot(b[0] - a[0], b[1] - a[1], b[2] - a[2]);
        const auto close = [](double left, double right) {
            return std::abs(left - right) <= 1e-9 * std::max(std::abs(left), std::abs(right));
        };
        const double duration = 2 * move.ramp + move.cruise;
        const double timeRounding = 2 * std::numeric_limits<double>::epsilon() * move.end;
        if (!close(move.peak, move.accel * move.ramp) ||
            !close(move.length, move.peak * (move.ramp + move.cruise)) ||
            std::abs(move.end - move.start - duration) > timeRounding + 1e-9 * duration)
            throw std::invalid_argument("Motion timing or distance does not match the acceleration profile");
        if (move.id != ++count || move.start != end || move.segment < segment || move.segment > segment + 1 ||
            (count > 1 && move.from != previous))
            throw std::invalid_argument("Motion records must be ordered and contiguous");
        end = move.end;
        previous = move.to;
        segment = move.segment;
        return true;
    }

private:
    std::ifstream input;
    std::size_t count = 0, segment = 0;
    double end = 0.;
    Point previous{};
};
}

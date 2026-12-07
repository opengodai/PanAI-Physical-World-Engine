#include "thermal_exchange_core.hpp"
#include <algorithm>
#include <cstddef>
#include <thread>
#include <vector>

namespace {
using panai::thermal::Segment;
constexpr std::size_t max_segments=1u<<20;
}

// Stable, bounded C ABI for the Python workbench. No allocation ownership
// crosses the language boundary. Results are in original segment order.
extern "C" int panai_thermal_exchange_cpu(const Segment* segments,
    std::size_t count, double* output, unsigned workers) noexcept {
    if (count>max_segments || workers<1 || workers>8
        || (count && (!segments || !output))) return 1;
    for (std::size_t i=0;i<count;++i)
        if (!panai::thermal::valid(segments[i])) return 1;
    try {
        auto process=[&](std::size_t begin,std::size_t end) {
            for (std::size_t i=begin;i<end;++i)
                output[i]=panai::thermal::delivered(segments[i]);
        };
        const unsigned threads=static_cast<unsigned>(std::min<std::size_t>(
            workers,std::max<std::size_t>(1,count/512)));
        std::vector<std::thread> pool;
        pool.reserve(threads-1);
        try {
            for (unsigned t=1;t<threads;++t)
                pool.emplace_back(process,count*t/threads,count*(t+1)/threads);
            process(0,count/threads);
        } catch (...) {
            for (auto& thread:pool) if (thread.joinable()) thread.join();
            return 2;
        }
        for (auto& thread:pool) thread.join();
        for (std::size_t i=0;i<count;++i)
            if (!std::isfinite(output[i])) return 3;
        return 0;
    } catch (...) { return 2; }
}

#include "panai/thermal_exchange.h"
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <unordered_set>
#include <vector>

namespace {
bool positive(double value) { return std::isfinite(value) && value>0.; }
bool nonnegative(double value) { return std::isfinite(value) && value>=0.; }
double dot(const std::vector<double>& a,const std::vector<double>& b) {
    long double sum=0.;
    for(std::size_t i=0;i<a.size();++i) sum+=static_cast<long double>(a[i])*b[i];
    return static_cast<double>(sum);
}
double maximum(const std::vector<double>& v) {
    double result=0.;
    for(double value:v) result=std::max(result,std::abs(value));
    return result;
}
}

extern "C" int panai_thermal_network_step(const PanAIThermalNode* nodes,std::size_t n,
    const PanAIThermalEdge* edges,std::size_t m,double dt,double* output,double* max_residual) noexcept {
    if(!nodes || !output || !max_residual || !n || n>4096 || m>32768 ||
       (m && !edges) || !positive(dt) || dt>86400.) return 1;
    try {
        std::vector<double> storage(n),diag(n),rhs(n),x(n),r(n),z(n),p(n),ap(n);
        double scale=1.;
        for(std::size_t i=0;i<n;++i) {
            const auto& a=nodes[i];
            if(!positive(a.capacity_j_per_k) || a.capacity_j_per_k>1e12 ||
               !nonnegative(a.temperature_k) || a.temperature_k>1e6 ||
               !nonnegative(a.ambient_k) || a.ambient_k>1e6 ||
               !nonnegative(a.ambient_w_per_k) || a.ambient_w_per_k>1e9 ||
               !std::isfinite(a.input_w) || std::abs(a.input_w)>1e12) return 1;
            storage[i]=a.capacity_j_per_k/dt;
            diag[i]=storage[i]+a.ambient_w_per_k;
            rhs[i]=a.input_w+a.ambient_w_per_k*(a.ambient_k-a.temperature_k);
            if(!positive(storage[i]) || !std::isfinite(rhs[i])) return 1;
        }
        std::unordered_set<std::uint64_t> pairs;
        for(std::size_t k=0;k<m;++k) {
            const auto& e=edges[k];
            if(e.source>=n || e.target>=n || e.source==e.target ||
               !positive(e.conductance_w_per_k) || e.conductance_w_per_k>1e9) return 1;
            const auto lo=std::min(e.source,e.target),hi=std::max(e.source,e.target);
            if(!pairs.insert((static_cast<std::uint64_t>(lo)<<32)|hi).second) return 1;
            const double g=e.conductance_w_per_k;
            diag[e.source]+=g; diag[e.target]+=g;
            // Solve for temperature increments, avoiding cancellation of large
            // absolute storage terms in the right hand side.
            const double flux=g*(nodes[e.target].temperature_k-nodes[e.source].temperature_k);
            rhs[e.source]+=flux; rhs[e.target]-=flux;
        }
        for(std::size_t i=0;i<n;++i) {
            if(!positive(diag[i]) || !std::isfinite(rhs[i])) return 1;
            r[i]=rhs[i]; z[i]=p[i]=r[i]/diag[i];
            scale=std::max(scale,std::abs(rhs[i]));
        }
        const double tolerance=1e-8+1e-11*scale;
        auto matvec=[&](const std::vector<double>& v,std::vector<double>& result) {
            for(std::size_t i=0;i<n;++i)
                result[i]=(storage[i]+nodes[i].ambient_w_per_k)*v[i];
            for(std::size_t k=0;k<m;++k) {
                const auto& e=edges[k];
                const double flow=e.conductance_w_per_k*(v[e.source]-v[e.target]);
                result[e.source]+=flow; result[e.target]-=flow;
            }
        };
        double rz=dot(r,z);
        for(std::size_t iteration=0;maximum(r)>tolerance && iteration<std::min<std::size_t>(8192,4*n+32);++iteration) {
            matvec(p,ap);
            const double denom=dot(p,ap);
            if(!positive(denom) || !positive(rz)) return 4;
            const double alpha=rz/denom;
            for(std::size_t i=0;i<n;++i) {
                x[i]+=alpha*p[i]; r[i]-=alpha*ap[i];
                z[i]=r[i]/diag[i];
            }
            if(maximum(r)<=tolerance) break;
            const double next=dot(r,z);
            if(!positive(next)) return 4;
            const double beta=next/rz;
            for(std::size_t i=0;i<n;++i) p[i]=z[i]+beta*p[i];
            rz=next;
        }
        matvec(x,ap);
        double residual=0.;
        for(std::size_t i=0;i<n;++i) {
            const double error=rhs[i]-ap[i];
            const double value=nodes[i].temperature_k+x[i];
            if(!std::isfinite(error) || !nonnegative(value) || value>1e6) return 4;
            residual=std::max(residual,std::abs(error));
        }
        if(residual>tolerance) return 4;
        for(std::size_t i=0;i<n;++i) output[i]=nodes[i].temperature_k+x[i];
        *max_residual=residual;
        return 0;
    } catch(...) { return 2; }
}

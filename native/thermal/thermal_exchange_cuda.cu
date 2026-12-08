#include "thermal_exchange_core.hpp"
#include <cuda_runtime.h>
#include <cstddef>

namespace {
using panai::thermal::Segment;
template<class T> struct Buffer {
    T* ptr=nullptr;
    ~Buffer() { if(ptr) cudaFree(ptr); }
    bool allocate(std::size_t count) {
        return cudaMalloc(reinterpret_cast<void**>(&ptr),count*sizeof(T))==cudaSuccess;
    }
};
__global__ void exchange(const Segment* segments,std::size_t count,double* output) {
    const std::size_t i=blockIdx.x*blockDim.x+threadIdx.x;
    if(i<count) output[i]=panai::thermal::delivered(segments[i]);
}
}

// Explicit CUDA path for reproducible CPU/GPU comparison. No implicit fallback.
extern "C" int panai_thermal_exchange_cuda(const Segment* segments,
    std::size_t count,double* output,unsigned /*reserved*/) noexcept {
    if(count>(1u<<20) || (count && (!segments || !output))) return 1;
    if(!count) return 0;
    for(std::size_t i=0;i<count;++i)
        if(!panai::thermal::valid(segments[i])) return 1;
    if(cudaSetDevice(0)!=cudaSuccess) return 2;
    Buffer<Segment> input;
    Buffer<double> result;
    if(!input.allocate(count) || !result.allocate(count)) return 2;
    if(cudaMemcpy(input.ptr,segments,count*sizeof(Segment),cudaMemcpyHostToDevice)!=cudaSuccess) return 2;
    exchange<<<static_cast<unsigned>((count+255)/256),256>>>(input.ptr,count,result.ptr);
    if(cudaGetLastError()!=cudaSuccess ||
       cudaMemcpy(output,result.ptr,count*sizeof(double),cudaMemcpyDeviceToHost)!=cudaSuccess) return 2;
    for(std::size_t i=0;i<count;++i) if(!std::isfinite(output[i])) return 3;
    return 0;
}

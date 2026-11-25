#include "casting-cuda.hpp"
#include <cuda_runtime.h>
#include <algorithm>
#include <array>
#include <charconv>
#include <cmath>
#include <cstdint>
#include <iomanip>
#include <limits>
#include <numeric>
#include <set>
#include <sstream>
#include <stdexcept>
#include <type_traits>
#include <utility>

namespace panai::casting {
namespace {
void ok(cudaError_t status, const char* operation) {
    if (status != cudaSuccess) throw std::runtime_error(std::string(operation) + ": " + cudaGetErrorString(status));
}
template<class T> struct Buffer {
    T* ptr = nullptr;
    Buffer() = default;
    Buffer(const Buffer&) = delete;
    ~Buffer() { if (ptr) cudaFree(ptr); }
    void allocate(size_t size) { ok(cudaMalloc(&ptr, size * sizeof(T)), "allocate CUDA storage"); }
    void put(const T* src, size_t count, cudaStream_t stream) {
        ok(cudaMemcpyAsync(ptr, src, count * sizeof(T), cudaMemcpyHostToDevice, stream), "upload CUDA data");
    }
};
template<class T> struct Pinned {
    T* ptr = nullptr;
    Pinned() = default;
    Pinned(const Pinned&) = delete;
    ~Pinned() { if (ptr) cudaFreeHost(ptr); }
    void allocate(size_t n) { ok(cudaMallocHost(&ptr, n*sizeof(T)), "allocate pinned transfer storage"); }
    void get(const T* src, size_t n, cudaStream_t stream) {
        ok(cudaMemcpyAsync(ptr, src, n*sizeof(T), cudaMemcpyDeviceToHost, stream), "read CUDA result");
    }
};
struct State { double energy, freeze, nextT, loss, coreLoss; };
struct Weights { double mass, wall, core; };
__device__ double product(int row, const int* offsets, const int* columns, const double* values, const double* x) {
    double sum=0.;
    for (int k=offsets[row]; k<offsets[row+1]; ++k) sum += values[k]*x[columns[k]];
    return sum;
}
__global__ void applyRows(int n, const int* offsets, const int* cols, const double* val, const double* x, double* out) {
    int i=blockIdx.x*blockDim.x+threadIdx.x;
    if (i<n) out[i]=product(i,offsets,cols,val,x);
}
__device__ double inverseEnthalpy(double e, ThermalLaw law) {
    const double sp=e/law.density;
    if (sp<=0.) return law.solidus+sp/law.heat;
    const double transition=law.density*(law.heat*(law.liquidus-law.solidus)+law.latent);
    if (e>=transition) return law.solidus+(sp-law.latent)/law.heat;
    return law.solidus+sp/(law.heat+law.latent/(law.liquidus-law.solidus));
}
__global__ void advanceRows(int n, const int* offsets, const int* cols, const double* val, const double* temp,
                            const Weights* weights, ThermalLaw law, int step, State* states) {
    int i=blockIdx.x*blockDim.x+threadIdx.x;
    if (i>=n) return;
    const Weights w=weights[i];
    State s=states[i];
    s.loss=0.; s.coreLoss=0.; s.nextT=temp[i];
    if (w.mass>0.) {
        const double fromCore=w.core*(temp[i]-law.coreAmbient);
        const double flux=w.wall*(temp[i]-law.ambient)+fromCore;
        const double next=s.energy-law.dt*(product(i,offsets,cols,val,temp)+flux)/w.mass;
        if (s.freeze<0. && s.energy>0. && next<=0.) s.freeze=law.dt*(step+s.energy/(s.energy-next));
        s.energy=next; s.nextT=inverseEnthalpy(next,law);
        s.loss=law.dt*flux; s.coreLoss=law.dt*fromCore;
    }
    states[i]=s;
}
// A row with no dependency edge to another row in its level can be updated
// concurrently. The two sums retain the native owner/face accumulation order.
template<bool forward>
__device__ void updateSweepRow(int row, const int* offsets, const int* split,
                               const int* columns, const double* values, double* x,
                               const double* source, double* forwardRhs) {
    const int diagonal = offsets[row];
    double rhs;
    if constexpr (forward) {
        rhs = source[row];
        for (int j = diagonal + 1; j < split[row]; ++j)
            rhs -= values[j] * x[columns[j]];
        forwardRhs[row] = rhs;
    } else {
        rhs = forwardRhs[row];
    }
    for (int j = split[row]; j < offsets[row + 1]; ++j)
        rhs -= values[j] * x[columns[j]];
    x[row] = rhs / values[diagonal];
}

template<bool forward>
__global__ void sweepSmall(int levels, const int* bounds, const int* order,
                           const int* offsets, const int* split, const int* columns,
                           const double* values, double* x, const double* source, double* forwardRhs) {
    for (int level = 0; level < levels; ++level) {
        for (int j = bounds[level] + threadIdx.x; j < bounds[level+1]; j += blockDim.x)
            updateSweepRow<forward>(order[j], offsets, split, columns, values, x, source, forwardRhs);
        __syncthreads();
    }
}
template<bool forward>
__global__ void sweepLevel(int count, const int* order, const int* offsets, const int* split,
                           const int* columns, const double* values, double* x,
                           const double* source, double* forwardRhs) {
    const int i = blockIdx.x * blockDim.x + threadIdx.x;
    if (i < count) updateSweepRow<forward>(order[i], offsets, split, columns, values, x, source, forwardRhs);
}
struct LevelPlan {
    Buffer<int> order, bounds;
    std::vector<int> boundaries;
    void build(const std::vector<int>& levels, cudaStream_t stream) {
        const int count = 1 + *std::max_element(levels.begin(), levels.end());
        boundaries.assign(count+1, 0);
        for (int level : levels) ++boundaries[level+1];
        std::partial_sum(boundaries.begin(), boundaries.end(), boundaries.begin());
        auto next = boundaries;
        std::vector<int> rows(levels.size());
        for (size_t i=0; i<levels.size(); ++i) rows[next[levels[i]]++] = static_cast<int>(i);
        bounds.allocate(boundaries.size()); order.allocate(rows.size());
        bounds.put(boundaries.data(), boundaries.size(), stream);
        order.put(rows.data(), rows.size(), stream);
        ok(cudaStreamSynchronize(stream), "prepare sweep dependency levels");
    }
};

struct Card {
    int id,first,rows,nnz,nnzBegin,halo=0;
    std::array<char,32> pci{};
    cudaStream_t stream=nullptr;
    cudaEvent_t start=nullptr, stop=nullptr;
    uint64_t products=0, updates=0, sweeps=0;
    double kernelMs=0;
    std::vector<int> remoteColumns;
    Buffer<int> offset, column;
    Buffer<double> value, x, result;
    LevelPlan forward, backward;
    Buffer<int> split;
    Buffer<double> sweepRhs, forwardRhs;
    Buffer<Weights> weights;
    Buffer<State> state;
    Pinned<double> input, output;
    Pinned<State> stateOutput;
    Card(int device,int begin,int end,const int* row,const int* col,int n,bool ordered)
        :id(device),first(begin),rows(end-begin),nnz(row[end]-row[begin]),nnzBegin(row[begin]) {
        ok(cudaSetDevice(id),"select CUDA device");
        ok(cudaDeviceGetPCIBusId(pci.data(),pci.size(),id),"identify CUDA device");
        std::vector<int> localRow(rows+1), localCol(nnz);
        std::vector<int> ghosts;
        for (int i=0;i<nnz;++i) {
            const int c=col[nnzBegin+i];
            if(c<0 || c>=n) throw std::invalid_argument("Invalid CSR column");
            if(c<first || c>=end) ghosts.push_back(c);
        }
        std::sort(ghosts.begin(),ghosts.end());
        ghosts.erase(std::unique(ghosts.begin(),ghosts.end()),ghosts.end());
        remoteColumns=std::move(ghosts); halo=static_cast<int>(remoteColumns.size());
        for (int i=0;i<=rows;++i) localRow[i]=row[begin+i]-nnzBegin;
        for (int i=0;i<nnz;++i) {
            const int c=col[nnzBegin+i];
            localCol[i]=(c>=first && c<end) ? c-first : rows+static_cast<int>(
                std::lower_bound(remoteColumns.begin(),remoteColumns.end(),c)-remoteColumns.begin());
        }
        offset.allocate(rows+1); column.allocate(std::max(1,nnz)); value.allocate(std::max(1,nnz));
        x.allocate(rows+halo); result.allocate(rows); input.allocate(rows+halo); output.allocate(rows);
        try {
        ok(cudaStreamCreateWithFlags(&stream,cudaStreamNonBlocking),"create compute stream");
        ok(cudaEventCreate(&start),"create timing event"); ok(cudaEventCreate(&stop),"create timing event");
        offset.put(localRow.data(),rows+1,stream);
        if (nnz) column.put(localCol.data(),nnz,stream);
        ok(cudaStreamSynchronize(stream),"prepare row partition");
        if (ordered) prepareLevels(row, col);
        } catch (...) {
            releaseStream();
            throw;
        }
    }
    void prepareLevels(const int* row, const int* col) {
        std::vector<int> forwardLevel(rows,0),backwardLevel(rows,0),upperStart(rows);
        for (int i=0; i<rows; ++i) {
            const int global = first+i;
            if (row[global] == row[global+1] || col[row[global]] != global)
                throw std::invalid_argument("LDU sweep requires the diagonal at the start of each row");
            int j=row[global]+1;
            while (j<row[global+1] && col[j]<global) {
                if (col[j]>=first) forwardLevel[i]=std::max(forwardLevel[i],1+forwardLevel[col[j]-first]);
                ++j;
            }
            upperStart[i]=j-nnzBegin;
            for (;j<row[global+1];++j) if (col[j]<=global)
                throw std::invalid_argument("Unexpected LDU face order");
        }
        for (int i=rows-1; i>=0; --i) {
            const int global=first+i;
            for (int j=upperStart[i]+nnzBegin; j<row[global+1]; ++j)
                if (col[j]<first+rows) backwardLevel[i]=std::max(backwardLevel[i],1+backwardLevel[col[j]-first]);
        }
        split.allocate(rows); split.put(upperStart.data(),rows,stream);
        sweepRhs.allocate(rows); forwardRhs.allocate(rows);
        forward.build(forwardLevel,stream); backward.build(backwardLevel,stream);
    }
    template<bool isForward> void sweepPartition(double* solution,const double* source) {
        if (!split.ptr) throw std::logic_error("Missing LDU sweep layout");
        ok(cudaSetDevice(id),"select CUDA smoother partition");
        if constexpr (isForward) sweepRhs.put(source+first,rows,stream);
        begin(solution);
        const auto& plan=isForward ? forward : backward;
        int levels=static_cast<int>(plan.boundaries.size())-1;
        if (rows<=4096) {
            sweepSmall<isForward><<<1,128,0,stream>>>(levels,plan.bounds.ptr,plan.order.ptr,offset.ptr,split.ptr,
                column.ptr,value.ptr,x.ptr,sweepRhs.ptr,forwardRhs.ptr);
        } else {
            for (int l=0;l<levels;++l) {
                const int size=plan.boundaries[l+1]-plan.boundaries[l];
                sweepLevel<isForward><<<(size+127)/128,128,0,stream>>>(size,plan.order.ptr+plan.boundaries[l],
                    offset.ptr,split.ptr,column.ptr,value.ptr,x.ptr,sweepRhs.ptr,forwardRhs.ptr);
                ok(cudaGetLastError(),"launch CUDA triangular level");
            }
        }
        endKernel();
        output.get(x.ptr,rows,stream);
        wait();
        std::copy_n(output.ptr,rows,solution+first);
    }
    void releaseStream() {
        if (stream) cudaStreamSynchronize(stream);
        if (start) cudaEventDestroy(start);
        if (stop) cudaEventDestroy(stop);
        if (stream) cudaStreamDestroy(stream);
    }
    ~Card() {
        cudaSetDevice(id);
        releaseStream();
    }
    void begin(const double* global) {
        ok(cudaSetDevice(id),"select compute stream");
        std::copy_n(global+first,rows,input.ptr);
        for (int j=0;j<halo;++j) input.ptr[rows+j]=global[remoteColumns[j]];
        x.put(input.ptr,rows+halo,stream);
        ok(cudaEventRecord(start,stream),"start kernel timer");
    }
    void endKernel() {
        ok(cudaGetLastError(),"launch row kernel");
        ok(cudaEventRecord(stop,stream),"stop kernel timer");
    }
    void wait() {
        ok(cudaSetDevice(id),"select completed partition");
        ok(cudaStreamSynchronize(stream),"finish CUDA partition");
        float ms=0.; ok(cudaEventElapsedTime(&ms,start,stop),"measure CUDA kernel");
        kernelMs+=ms;
    }
};
}
struct CudaRows::Impl {
    std::vector<std::unique_ptr<Card>> cards;
    ThermalLaw law{};
    bool prepared=false;
    int caller=0;
    ~Impl() { cards.clear(); cudaSetDevice(caller); }
};
std::vector<int> CudaRows::parseDevices(const std::string& s) {
    std::vector<int> ids; size_t pos=0;
    while (true) {
        auto comma=s.find(',',pos), end=(comma==std::string::npos ? s.size():comma);
        int value=-1;
        auto parsed=std::from_chars(s.data()+pos,s.data()+end,value);
        if (parsed.ec!=std::errc{} || parsed.ptr!=s.data()+end || value<0 ||
            std::find(ids.begin(),ids.end(),value)!=ids.end()) throw std::invalid_argument("Expected distinct CUDA ordinals");
        ids.push_back(value);
        if(comma==std::string::npos) break;
        pos=comma+1;
    }
    return ids;
}
CudaRows::CudaRows(const std::vector<int>& ids,int n,const int* rows,const int* cols,bool ordered):impl_(std::make_unique<Impl>()) {
    int count; ok(cudaGetDeviceCount(&count),"enumerate GPUs"); ok(cudaGetDevice(&impl_->caller),"read caller device");
    if(ids.empty() || n<1 || ids.size()>static_cast<size_t>(n) || rows[0]!=0 || !std::is_sorted(rows,rows+n+1))
        throw std::invalid_argument("Invalid device partition or CSR rows");
    std::set<int> unique;
    for(auto id:ids) if(id<0 || id>=count || !unique.insert(id).second) throw std::invalid_argument("CUDA device unavailable or repeated");
    const auto k=static_cast<int64_t>(ids.size());
    for(int64_t p=0;p<k;++p) impl_->cards.push_back(std::make_unique<Card>(ids[p],p*n/k,(p+1)*n/k,rows,cols,n,ordered));
    ok(cudaSetDevice(impl_->caller),"restore caller device");
}
CudaRows::~CudaRows()=default;
void CudaRows::coefficients(const double* values) {
    for(auto& card:impl_->cards) {
        ok(cudaSetDevice(card->id),"select coefficient partition");
        if(card->nnz) card->value.put(values+card->nnzBegin,card->nnz,card->stream);
    }
    for(auto& card:impl_->cards) {
        ok(cudaSetDevice(card->id),"select coefficient stream");
        ok(cudaStreamSynchronize(card->stream),"finish coefficient upload");
    }
    ok(cudaSetDevice(impl_->caller),"restore caller device");
}
void CudaRows::multiply(const double* arg,double* output) {
    for(auto& c:impl_->cards) {
        c->begin(arg);
        applyRows<<<(c->rows+127)/128,128,0,c->stream>>>(c->rows,c->offset.ptr,c->column.ptr,c->value.ptr,c->x.ptr,c->result.ptr);
        c->endKernel(); c->output.get(c->result.ptr,c->rows,c->stream); ++c->products;
    }
    for(auto& c:impl_->cards) { c->wait(); std::copy_n(c->output.ptr,c->rows,output+c->first); }
    ok(cudaSetDevice(impl_->caller),"restore caller device");
}
void CudaRows::symmetricSweeps(double* solution,const double* source,int count) {
    if (count<0) throw std::invalid_argument("Negative sweep count");
    for (int sweep=0; sweep<count; ++sweep) {
        // Lower triangular dependencies flow from earlier to later partitions;
        // the reverse order is required for the upper triangular pass.
        for (auto& c:impl_->cards) c->sweepPartition<true>(solution,source);
        for (auto c=impl_->cards.rbegin(); c!=impl_->cards.rend(); ++c) {
            (*c)->sweepPartition<false>(solution,source);
            ++(*c)->sweeps;
        }
    }
    ok(cudaSetDevice(impl_->caller),"restore caller device");
}
void CudaRows::prepareThermal(const ThermalLaw& law,const double* mass,const double* wall,const double* core,
                              const double* energy,const double* freeze) {
    if(impl_->prepared) throw std::logic_error("Thermal coefficients already prepared");
    impl_->law=law;
    for(auto& c:impl_->cards) {
        ok(cudaSetDevice(c->id),"select thermal partition");
        c->weights.allocate(c->rows); c->state.allocate(c->rows); c->stateOutput.allocate(c->rows);
        std::vector<Weights> w(c->rows); std::vector<State> s(c->rows);
        for(int k=0;k<c->rows;++k) { const int i=c->first+k; w[k]={mass[i],wall[i],core[i]}; s[k]={energy[i],freeze[i],0.,0.,0.}; }
        c->weights.put(w.data(),w.size(),c->stream); c->state.put(s.data(),s.size(),c->stream);
        ok(cudaStreamSynchronize(c->stream),"initialize enthalpy state");
    }
    impl_->prepared=true; ok(cudaSetDevice(impl_->caller),"restore caller device");
}
void CudaRows::thermalStep(const double* t,int step,double* e,double* freeze,double* next,double& loss,double& coreLoss) {
    if(!impl_->prepared) throw std::logic_error("Thermal coefficients unavailable");
    for(auto& c:impl_->cards) {
        c->begin(t);
        advanceRows<<<(c->rows+127)/128,128,0,c->stream>>>(c->rows,c->offset.ptr,c->column.ptr,c->value.ptr,c->x.ptr,c->weights.ptr,impl_->law,step,c->state.ptr);
        c->endKernel(); c->stateOutput.get(c->state.ptr,c->rows,c->stream); ++c->updates;
    }
    for(auto& c:impl_->cards) {
        c->wait();
        for(int j=0;j<c->rows;++j) {
            const int i=c->first+j; const State& s=c->stateOutput.ptr[j];
            if(!std::isfinite(s.energy) || !std::isfinite(s.nextT) || s.nextT<=0.) throw std::runtime_error("Invalid CUDA thermal state");
            e[i]=s.energy;freeze[i]=s.freeze;if(next) next[i]=s.nextT;
            loss+=s.loss;coreLoss+=s.coreLoss;
        }
    }
    ok(cudaSetDevice(impl_->caller),"restore caller device");
}
std::string CudaRows::evidence() const {
    std::ostringstream out;out<<std::setprecision(17)<<"[";
    bool first=true;
    for(const auto& c:impl_->cards) {
        if(!first)out<<",";first=false;
        out<<"{\"device\":"<<c->id<<",\"pciBus\":\""<<c->pci.data()<<"\",\"firstRow\":"<<c->first
           <<",\"rows\":"<<c->rows<<",\"nonzeros\":"<<c->nnz<<",\"haloValues\":"<<c->halo
           <<",\"symmetricSweeps\":"<<c->sweeps<<",\"matrixProducts\":"<<c->products<<",\"enthalpySteps\":"<<c->updates<<",\"kernelMs\":"<<c->kernelMs<<"}";
    }
    return out.str()+"]";
}
}

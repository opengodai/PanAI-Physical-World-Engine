#include "model.hpp"
#include <algorithm>
#include <cmath>
#include <fstream>
#include <iomanip>
#include <limits>
#include <sstream>

namespace cae {
namespace {
// End points are retained. Ongoing cycles are counted at full weight, and
// unmatched ranges at each end of an open record each have weight one half.
class Rainflow {
    std::vector<double> stack;
    double previous=0.;
    int direction=0;
    bool started=false;
    template<class Count> void reversal(double value,Count& count) {
        stack.push_back(value);
        while(stack.size()>=3) {
            size_t n=stack.size();
            double a=stack[n-3],b=stack[n-2];
            if(std::abs(b-a)>std::abs(value-b)) break;
            if(n==3) {
                count(a,b,.5); stack.erase(stack.begin());
            } else {
                count(a,b,1.); stack.resize(n-3); stack.push_back(value);
            }
        }
    }
public:
    void write(std::ostream& out) const {
        out<<started<<' '<<previous<<' '<<direction<<' '<<stack.size();
        for(double v:stack) out<<' '<<v;
        out<<'\n';
    }
    void read(std::istream& in,int samples) {
        size_t length=0;
        require(bool(in>>started>>previous>>direction>>length) && started && std::isfinite(previous) &&
                std::abs(direction)<=1 && length>0 && length<=size_t(samples),"Invalid rainflow checkpoint");
        stack.resize(length);
        for(double& v:stack) require(bool(in>>v) && std::isfinite(v),"Invalid open reversal");
    }
    template<class Count> void sample(double value,Count& count) {
        if(!started) { previous=value; started=true; reversal(value,count); return; }
        if(value==previous) return;
        int next=value>previous ? 1 : -1;
        if(direction && next!=direction) reversal(previous,count);
        direction=next; previous=value;
    }
    template<class Count> void finish(Count& count) {
        if(direction) reversal(previous,count);
        for(size_t i=1;i<stack.size();++i) count(stack[i-1],stack[i],.5);
    }
};
double damagePerCycle(double amplitude,double mean,const Case& c) {
    if(amplitude==0.) return 0.;
    const auto& l=c.life;
    double logReversals;
    if(!c.strainLife) {
        if(c.ultimate>0.) {
            require(mean<c.ultimate,"Cycle mean reaches the Goodman singularity");
            amplitude/=1.-mean/c.ultimate;
        }
        logReversals=(std::log(amplitude)-std::log(l.strength))/l.exponent;
    } else {
        // Solve the monotone Coffin-Manson-Basquin equation in log reversals.
        auto strain=[&](double x){return l.strength/l.young*std::exp(l.exponent*x)
                                         +l.ductility*std::exp(l.ductilityExponent*x);};
        double lo=-700.,hi=700.;
        if(strain(hi)>amplitude) return 0.;
        require(strain(lo)>=amplitude,"Strain amplitude exceeds the life-law numerical range");
        for(int i=0;i<100;++i) {
            double mid=.5*(lo+hi);
            if(strain(mid)>amplitude) lo=mid; else hi=mid;
        }
        logReversals=.5*(lo+hi);
    }
    return finite(2.*std::exp(-logReversals),"damage per cycle");
}
}
Report fatigue(Domain& d,const Case& c,panai::StagedDirectory& out) {
    size_t count=d.cells.size();
    std::vector<Rainflow> counters(count);
    Field damage=zeros(count),cycles=zeros(count);
    std::ofstream table(out.file("cycles.csv"));
    table.exceptions(std::ios::badbit|std::ios::failbit);
    table<<"element,amplitude,mean,count,damage\n"<<std::setprecision(17);
    auto record=[&](size_t i) {
        return [&,i](double a,double b,double weight) {
            double amp=std::abs(b-a)*.5,mean=.5*a+.5*b;
            double increment=weight*damagePerCycle(amp,mean,c);
            damage[i]+=increment; cycles[i]+=weight;
            table<<i<<','<<amp<<','<<mean<<','<<weight<<','<<increment<<'\n';
        };
    };
    int samples=0,linear=0;
    if(!c.initialState.empty()) {
        std::ifstream saved(c.initialState/"rainflow-state.txt");
        std::string header; size_t n=0;
        require(bool(saved>>header>>n>>samples) && header=="PANAI_RAINFLOW_V1" && n==count && samples>=2,
                "Incompatible rainflow state");
        for(size_t i=0;i<count;++i) {
            require(bool(saved>>damage[i]>>cycles[i]) && std::isfinite(damage[i]) && damage[i]>=0 &&
                    std::isfinite(cycles[i]) && cycles[i]>=0,"Invalid cumulative fatigue state");
            counters[i].read(saved,samples);
        }
        saved>>std::ws;require(saved.eof(),"Extra fatigue restart records");
    }
    double residual=0.;
    if(c.history.empty()) {
        // Linear elasticity with proportional loads: the unit FE response
        // determines signed element stress or strain at every history sample.
        auto k=stiffness(d,c); auto f=d.forces(c);
        auto bc=d.prescribed(c,1.);
        auto u=solveLinear(*k,f,bc,c.tolerance,linear);
        auto r=zeros(d.dofs()); k->Mult(u,r);
        double scale=std::max({f.Norml2(),r.Norml2(),1.e-30}); r-=f;
        residual=rowNorm(r,bc)/scale;
        require(residual<=c.tolerance,"Fatigue stress recovery failed equilibrium");
        auto unit=zeros(count);
        for(size_t i=0;i<count;++i) {
            const auto& e=d.cells[i]; const auto& mat=c.materials.at(e.attribute);
            for(const auto& q:e.points) {
                auto eps=symmetric(gradient(e,q,u)); int axis=c.stressAxis;
                double s=c.strainLife ? eps[axis][axis] : mat.lambda()*trace(eps)+2*mat.shear()*eps[axis][axis];
                unit[i]+=s*q.weight/e.volume;
            }
        }
        d.save(out.file(c.strainLife?"unit-strain.gf":"unit-stress.gf"),unit,"cell");
        for(const auto& step:c.steps) {
            for(size_t i=0;i<count;++i) { auto add=record(i); counters[i].sample(unit[i]*step.factor,add); }
            ++samples;
        }
    } else {
        std::ifstream stream(c.history);
        require(bool(stream),"Cannot read element history");
        std::string row;
        std::ostringstream expected; expected<<"time_s";
        for(size_t i=0;i<count;++i) expected<<",cell_"<<i;
        require(bool(std::getline(stream,row)),"Empty element history");
        if(!row.empty() && row.back()=='\r') row.pop_back();
        require(row==expected.str(),"History columns must identify every element in mesh order");
        double last=-std::numeric_limits<double>::infinity();
        int segmentSamples=0;
        while(std::getline(stream,row)) {
            std::istringstream line(row); double time;
            require(bool(line>>time) && finite(time,"time")>last,"Invalid history time"); last=time;
            for(size_t i=0;i<count;++i) {
                char comma; double value;
                require(bool(line>>comma>>value) && comma==',',"Missing history sample");
                auto add=record(i); counters[i].sample(finite(value,"history sample"),add);
            }
            line>>std::ws; require(line.eof(),"Extra history column"); ++samples; ++segmentSamples;
        }
        require(stream.eof() && segmentSamples>=2,"At least two ordered history samples required");
    }
    // Save before closing residual half cycles: they can become full cycles in the next record.
    std::ofstream saved(out.file("rainflow-state.txt")); saved.exceptions(std::ios::failbit|std::ios::badbit);
    saved<<std::setprecision(17)<<"PANAI_RAINFLOW_V1 "<<count<<' '<<samples<<'\n';
    for(size_t i=0;i<count;++i) { saved<<damage[i]<<' '<<cycles[i]<<' '; counters[i].write(saved); }
    saved.close();
    for(size_t i=0;i<count;++i) { auto add=record(i); counters[i].finish(add); }
    table.close();
    d.save(out.file("miner-damage.gf"),damage,"cell"); d.save(out.file("cycle-count.gf"),cycles,"cell");
    return {{"samples",samples},{"linearIterations",linear},{"relativeResidual",residual},
            {"maxMinerDamage",damage.Max()},{"maxCycleCount",cycles.Max()}};
}
}

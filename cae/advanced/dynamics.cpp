#include "model.hpp"
#include <algorithm>
#include <cmath>
#include <fstream>
#include <sstream>

namespace cae {
namespace {
Field product(const Matrix& matrix,const Field& x) {
    auto y=zeros(x.Size()); matrix.Mult(x,y); return y;
}
double quadratic(const Matrix& m,const Field& x) { return mfem::InnerProduct(product(m,x),x); }
}
Report dynamics(Domain& d,const Case& c,panai::StagedDirectory& out) {
    auto k=stiffness(d,c), m=mass(d,c);
    const auto f=d.forces(c);
    auto baseline=zeros(d.dofs());
    if(!c.constantLoad.empty()) {
        Case fixedLoad; fixedLoad.nodalLoad=c.constantLoad; baseline=d.forces(fixedLoad);
    }
    auto totalForce=[&](double factor) { Field force(baseline); force.Add(factor,f); return force; };
    const bool explicitStep=c.integrator=="central-difference";
    const bool generalized=c.integrator=="generalized-alpha";
    const double am=generalized ? (2*c.spectralRadius-1)/(c.spectralRadius+1) : 0.;
    const double af=generalized ? c.spectralRadius/(1+c.spectralRadius) : 0.;
    const double gamma=.5+af-am, beta=.25*std::pow(1+af-am,2);
    auto clamp=d.prescribed(c,0.);
    Field lump(d.dofs()); m->GetRowSums(lump);
    double stableStep=0.;
    if(explicitStep) {
        require(c.stiffnessDamping==0 && c.massDamping==0,"Central difference requires zero damping");
        double bound=0.;
        for(int i=0;i<lump.Size();++i) if(!clamp.count(i)) {
            require(lump[i]>0.,"Nonpositive nodal mass");
            bound=std::max(bound,k->GetRowNorml1(i)/lump[i]);
        }
        require(bound>0.,"Explicit dynamics needs free DOFs");
        stableStep=2./std::sqrt(bound);
        for(const auto& s:c.supports) require(s.value==0,"Explicit dynamics supports stationary prescribed nodes");
        auto diagonal=std::make_unique<Matrix>(d.dofs());
        for(int i=0;i<lump.Size();++i) diagonal->Add(i,i,lump[i]);
        diagonal->Finalize(0); m=std::move(diagonal);
    }
    std::unique_ptr<Matrix> damp(mfem::Add(c.massDamping,*m,c.stiffnessDamping,*k));
    auto u=zeros(d.dofs()), v=u, a=u;
    const auto initial=c.steps.front();
    const auto u0=d.prescribed(c,initial.factor);
    int linear=0;
    if(c.initialState.empty()) {
        for(auto [i,x]:u0) u[i]=x;
        double slope=(c.steps[1].factor-initial.factor)/(c.steps[1].time-initial.time);
        for(auto [i,x]:d.prescribed(c,slope)) v[i]=x;
        auto rhs=totalForce(initial.factor); rhs-=product(*k,u); rhs-=product(*damp,v);
        a=solveLinear(*m,rhs,clamp,c.tolerance,linear);
    } else {
        u=d.restore(c.initialState/"displacement.gf","vector"); v=d.restore(c.initialState/"velocity.gf","vector");
        a=d.restore(c.initialState/"acceleration.gf","vector");
        for(auto [i,x]:u0) require(std::abs(u[i]-x)<=1.e-12*(1+std::abs(x)),"Restart boundary differs");
    }
    auto reaction=[&](double factor) {
        auto r=product(*k,u); r+=product(*m,a); r+=product(*damp,v); r-=totalForce(factor); return r;
    };
    double kinetic=.5*quadratic(*m,v), elastic=.5*quadratic(*k,u);
    const double initialEnergy=kinetic+elastic;
    double work=0., dissipation=0., worst=0., maxBalance=0.;
    auto oldReaction=reaction(initial.factor);
    std::vector<std::vector<double>> records{{initial.time,kinetic,elastic,0,0,0,0}};
    for(size_t index=1;index<c.steps.size();++index) {
        const Step step=c.steps[index],last=c.steps[index-1];
        double dt=step.time-last.time;
        require(dt>0. && (!explicitStep || dt<stableStep),"Time step exceeds explicit stability bound");
        Field oldU(u),oldV(v),oldA(a),rhs=totalForce(step.factor);
        if(explicitStep) {
            u.Add(dt,v); u.Add(.5*dt*dt,a);
            v.Add(.5*dt,a);
            rhs-=product(*k,u);
            for(int i=0;i<a.Size();++i) a[i]=clamp.count(i) ? 0. : rhs[i]/lump[i];
            v.Add(.5*dt,a);
        } else {
            // Evaluate the generalized-alpha residual at its mass and force stages.
            u.Add(dt,v); u.Add((.5-beta)*dt*dt,a); v.Add((1-gamma)*dt,a);
            rhs=totalForce((1-af)*step.factor+af*last.factor);
            rhs.Add(-(1-af),product(*k,u)); rhs.Add(-(1-af),product(*damp,v));
            if(generalized) {
                rhs.Add(-am,product(*m,oldA)); rhs.Add(-af,product(*k,oldU)); rhs.Add(-af,product(*damp,oldV));
            }
            std::unique_ptr<Matrix> mm(mfem::Add(1.-am,*m,(1.-af)*gamma*dt,*damp));
            std::unique_ptr<Matrix> eff(mfem::Add(1.,*mm,(1.-af)*beta*dt*dt,*k));
            auto bc=d.prescribed(c,step.factor);
            for(auto& [i,target]:bc) target=(target-u[i])/(beta*dt*dt);
            a=solveLinear(*eff,rhs,bc,c.tolerance,linear);
            u.Add(beta*dt*dt,a); v.Add(gamma*dt,a);
        }
        auto r=reaction(step.factor);
        const double scale=std::max({totalForce(step.factor).Norml2(),product(*k,u).Norml2(),
                                     product(*m,a).Norml2(),product(*damp,v).Norml2(),1.e-30});
        Field stage(r);
        if(generalized) {
            stage*=1-af; stage.Add(af,oldReaction);
            Field delta=oldA; delta-=a; stage.Add(am-af,product(*m,delta));
        }
        const double relative=rowNorm(stage,clamp)/scale;
        require(relative<=c.tolerance*2,"Dynamic equilibrium residual exceeds tolerance");
        worst=std::max(worst,relative);
        auto du=u; du-=oldU;
        work+=mfem::InnerProduct(totalForce(.5*(step.factor+last.factor)),du);
        for(auto [i,x]:clamp) work+=.5*(r[i]+oldReaction[i])*du[i];
        oldReaction=r;
        auto mid=v; mid+=oldV; mid*=.5;
        dissipation+=dt*quadratic(*damp,mid);
        kinetic=.5*quadratic(*m,v); elastic=.5*quadratic(*k,u);
        double balance=kinetic+elastic+dissipation-initialEnergy-work;
        maxBalance=std::max(maxBalance,std::abs(balance));
        records.push_back({step.time,kinetic,elastic,work,dissipation,balance,relative});
    }
    d.save(out.file("displacement.gf"),u,"vector"); d.save(out.file("velocity.gf"),v,"vector");
    d.save(out.file("acceleration.gf"),a,"vector");
    Field support=zeros(d.dofs()); for(auto [i,x]:clamp) support[i]=oldReaction[i];
    d.save(out.file("reaction.gf"),support,"vector");
    saveTable(out.file("energy.csv"),"time_s,kinetic_J,elastic_J,external_work_J,dissipated_J,balance_J,relative_residual",records);
    return {{"steps",double(c.steps.size()-1)},{"linearIterations",linear},{"relativeResidual",worst},
            {"kineticEnergyJ",kinetic},{"strainEnergyJ",elastic},{"maxEnergyBalanceErrorJ",maxBalance},
            {"maxAbsDisplacementM",u.Normlinf()},{"explicitStabilityBoundS",stableStep}};
}
}

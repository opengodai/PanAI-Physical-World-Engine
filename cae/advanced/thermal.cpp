#include "model.hpp"
#include <algorithm>
#include <cmath>

namespace cae {
namespace {
void block(Matrix& dest,const Matrix& source,int row,int col,double scale,bool transpose=false) {
    for(int i=0;i<source.Height();++i) for(int k=source.GetI()[i];k<source.GetI()[i+1];++k) {
        const int j=source.GetJ()[k];
        dest.Add(row+(transpose?j:i),col+(transpose?i:j),scale*source.GetData()[k]);
    }
}
}
Report thermoelastic(Domain& d,const Case& c,panai::StagedDirectory& out) {
    for(const auto& [tag,m]:c.materials) require(c.thermal.count(tag),"Missing thermal material");
    require(c.thermal.size()==c.materials.size() && (!c.initialState.empty() || c.steps.front().factor==0.),
            "Invalid thermal material or initial load");
    const int n=d.nodes(), nu=d.dofs();
    auto stiffnessMatrix=stiffness(d,c);
    Matrix capacity(n), conduction(n), coupling(nu,n);
    auto flux=zeros(n);
    for(const auto& e:d.cells) {
        const auto& mat=c.thermal.at(e.attribute);
        const double beta=3*c.materials.at(e.attribute).bulk()*mat.expansion;
        for(const auto& q:e.points) for(size_t a=0;a<e.nodes.size();++a) {
            int i=e.nodes[a];
            if(c.heat.count(e.attribute)) flux[i]+=q.weight*q.shape[a]*c.heat.at(e.attribute);
            for(size_t b=0;b<e.nodes.size();++b) {
                int j=e.nodes[b];
                capacity.Add(i,j,q.weight*mat.capacity*q.shape[a]*q.shape[b]);
                conduction.Add(i,j,q.weight*mat.conductivity*dot(q.grad[a],q.grad[b]));
                for(int k=0;k<3;++k) coupling.Add(3*i+k,j,q.weight*beta*q.grad[a][k]*q.shape[b]);
            }
        }
    }
    for(const auto& face:d.faces) if(c.heatFlux.count(face.attribute))
        for(const auto& q:face.points) for(size_t a=0;a<face.nodes.size();++a)
            flux[face.nodes[a]]+=q.weight*q.shape[a]*c.heatFlux.at(face.attribute);
    capacity.Finalize(0); conduction.Finalize(0); coupling.Finalize(0);
    auto u=zeros(nu),theta=zeros(n),f=d.forces(c);
    if(!c.initialState.empty()) {
        u=d.restore(c.initialState/"displacement.gf","vector");
        theta=d.restore(c.initialState/"temperature.gf","scalar");
        require(theta.Min()>0,"Nonpositive restart temperature"); theta-=c.referenceK;
    }
    int linear=0;
    double worstU=0.,worstT=0.,worstBalance=0.,strainExchange=0.;
    std::vector<std::vector<double>> log;
    for(size_t index=1;index<c.steps.size();++index) {
        const auto step=c.steps[index]; const double dt=step.time-c.steps[index-1].time;
        Matrix a(nu+n);
        block(a,*stiffnessMatrix,0,0,1.); block(a,coupling,0,nu,-1.);
        block(a,coupling,nu,0,1.,true);
        block(a,capacity,nu,nu,1./c.referenceK); block(a,conduction,nu,nu,dt/c.referenceK);
        a.Finalize(0);
        auto load=zeros(nu+n),stored=zeros(n),history=zeros(n);
        capacity.Mult(theta,stored); coupling.MultTranspose(u,history);
        for(int i=0;i<nu;++i) load[i]=step.factor*f[i];
        for(int i=0;i<n;++i) load[nu+i]=(stored[i]+dt*step.factor*flux[i])/c.referenceK+history[i];
        auto fixed=d.prescribed(c,step.factor);
        Constraints thermalBC;
        for(auto [tag,t]:c.temperatures) for(int i:d.boundaryNodes.at(tag)) {
            const double delta=step.factor*(t-c.referenceK);
            auto [it,added]=thermalBC.emplace(i,delta);
            require(added || it->second==delta,"Conflicting temperature boundary conditions");
            fixed[nu+i]=delta;
        }
        auto x=solveLinear(a,load,fixed,c.tolerance,linear);
        Field deltaTheta(theta),deltaU(u);
        for(int i=0;i<nu;++i) u[i]=x[i];
        for(int i=0;i<n;++i) theta[i]=x[nu+i];
        require(theta.Min()+c.referenceK>0,"Nonpositive absolute temperature");
        deltaTheta*=-1.; deltaTheta+=theta; deltaU*=-1.; deltaU+=u;
        auto mech=zeros(nu), thermalForce=zeros(nu);
        stiffnessMatrix->Mult(u,mech); coupling.Mult(theta,thermalForce);
        double scaleU=std::max({mech.Norml2(),thermalForce.Norml2(),std::abs(step.factor)*f.Norml2(),1.e-30});
        mech-=thermalForce; mech.Add(-step.factor,f);
        const double resU=rowNorm(mech,d.prescribed(c,step.factor))/scaleU;
        auto change=zeros(n),coupledHeat=zeros(n),transport=zeros(n);
        capacity.Mult(deltaTheta,change); coupling.MultTranspose(deltaU,coupledHeat); coupledHeat*=c.referenceK;
        conduction.Mult(theta,transport); transport*=dt;
        const double scaleT=std::max({change.Norml2(),coupledHeat.Norml2(),transport.Norml2(),
                                       std::abs(dt*step.factor)*flux.Norml2(),1.e-30});
        auto residual=change; residual+=coupledHeat; residual+=transport; residual.Add(-dt*step.factor,flux);
        const double resT=rowNorm(residual,thermalBC)/scaleT;
        require(std::max(resU,resT)<=10*c.tolerance,"Coupled field residual exceeds tolerance");
        double supplied=dt*step.factor*flux.Sum();
        for(auto [i,value]:thermalBC) supplied+=residual[i];
        double balance=change.Sum()+coupledHeat.Sum()-supplied;
        strainExchange+=coupledHeat.Sum();
        log.push_back({step.time,theta.Min()+c.referenceK,theta.Max()+c.referenceK,change.Sum(),
                       coupledHeat.Sum(),supplied,balance,resU,resT});
        worstBalance=std::max(worstBalance,std::abs(balance));
        worstU=std::max(worstU,resU); worstT=std::max(worstT,resT);
    }
    Field kelvin(theta); kelvin+=c.referenceK;
    d.save(out.file("temperature.gf"),kelvin,"scalar"); d.save(out.file("displacement.gf"),u,"vector");
    saveTable(out.file("heat.csv"),"time_s,min_K,max_K,thermal_change_J,strain_heat_J,heat_supplied_J,balance_J,mechanical_residual,thermal_residual",log);
    return {{"linearIterations",linear},{"mechanicalResidual",worstU},{"thermalResidual",worstT},
            {"strainHeatJ",strainExchange},{"maxHeatBalanceErrorJ",worstBalance},{"minTemperatureK",kelvin.Min()},
            {"maxTemperatureK",kelvin.Max()},{"maxAbsDisplacementM",u.Normlinf()}};
}
}

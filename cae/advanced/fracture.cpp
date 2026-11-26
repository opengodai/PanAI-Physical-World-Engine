#include "model.hpp"
#include <algorithm>
#include <cmath>

namespace cae {
namespace {
struct Split {
    double positive, negative, volumetric;
};
Split split(Tensor strain,const Material& m) {
    const double tr=trace(strain);
    for(int i=0;i<3;++i) strain[i][i]-=tr/3.;
    return {.5*m.bulk()*std::pow(std::max(tr,0.),2)+m.shear()*inner(strain,strain),
            .5*m.bulk()*std::pow(std::min(tr,0.),2),tr};
}
// AT2 with volumetric/deviatoric energy split. At fixed phase and sign of
// volumetric strain, the elastic tangent also maps displacement to internal force.
std::unique_ptr<Matrix> degraded(const Domain& d,const Case& c,const Field& u,const Field& phase) {
    auto k=std::make_unique<Matrix>(d.dofs());
    for(const auto& e:d.cells) for(const auto& q:e.points) {
        const auto& m=c.materials.at(e.attribute);
        double damage=0.; for(size_t a=0;a<e.nodes.size();++a) damage+=q.shape[a]*phase[e.nodes[a]];
        const double g=c.residualStiffness+(1-c.residualStiffness)*(1-damage)*(1-damage);
        const double mu=m.shear()*g;
        const double lambda=m.bulk()*(trace(gradient(e,q,u))>=0 ? g : 1.)-2.*mu/3.;
        for(size_t a=0;a<e.nodes.size();++a) for(size_t b=0;b<e.nodes.size();++b)
            for(int i=0;i<3;++i) for(int j=0;j<3;++j)
                k->Add(3*e.nodes[a]+i,3*e.nodes[b]+j,q.weight*(lambda*q.grad[a][i]*q.grad[b][j]+
                      mu*(q.grad[a][j]*q.grad[b][i]+(i==j ? dot(q.grad[a],q.grad[b]) : 0.))));
    }
    k->Finalize(0); return k;
}
struct PhaseEquation {
    Matrix a;
    Field b;
    double crack=0.,elastic=0.;
    PhaseEquation(const Domain& d,const Case& c,const Field& u,const Field& phase):a(d.nodes()),b(zeros(d.nodes())) {
        for(const auto& e:d.cells) for(const auto& q:e.points) {
            const auto psi=split(symmetric(gradient(e,q,u)),c.materials.at(e.attribute));
            const auto& toughness=c.fracture.at(e.attribute);
            double damage=0.; Vec grad{};
            for(size_t i=0;i<e.nodes.size();++i) {
                damage+=q.shape[i]*phase[e.nodes[i]];
                grad=plus(grad,q.grad[i],phase[e.nodes[i]]);
            }
            const double g=c.residualStiffness+(1-c.residualStiffness)*std::pow(1-damage,2);
            elastic+=q.weight*(g*psi.positive+psi.negative);
            crack+=.5*q.weight*toughness.gc*(damage*damage/toughness.length+toughness.length*dot(grad,grad));
            const double drive=2*(1-c.residualStiffness)*psi.positive;
            for(size_t i=0;i<e.nodes.size();++i) {
                b[e.nodes[i]]+=q.weight*drive*q.shape[i];
                for(size_t j=0;j<e.nodes.size();++j)
                    a.Add(e.nodes[i],e.nodes[j],q.weight*((toughness.gc/toughness.length+drive)*q.shape[i]*q.shape[j]
                                  +toughness.gc*toughness.length*dot(q.grad[i],q.grad[j])));
            }
        }
        a.Finalize(0);
    }
};
double phaseKkt(const PhaseEquation& eq,const Field& phase,const Field& lower,Constraints& active) {
    Field r(phase.Size()),diag(phase.Size());
    eq.a.Mult(phase,r); r-=eq.b; eq.a.GetDiag(diag);
    double error=0.;
    for(int i=0;i<phase.Size();++i) {
        require(diag[i]>0,"Nonpositive phase tangent");
        const double trial=phase[i]-r[i]/diag[i];
        if(lower[i]==1. || (phase[i]>=1. && r[i]<=0.)) active[i]=1.;
        else if(phase[i]<=lower[i] && r[i]>=0.) active[i]=lower[i];
        error=std::max(error,std::abs(phase[i]-std::clamp(trial,lower[i],1.)));
    }
    return error;
}
}
Report fracture(Domain& d,const Case& c,panai::StagedDirectory& out) {
    for(const auto& [attr,m]:c.materials) require(c.fracture.count(attr),"Missing toughness for material");
    require(c.fracture.size()==c.materials.size(),"Unused toughness");
    auto phase=c.initialDamage.empty() ? zeros(d.nodes()) : d.restore(c.initialDamage,"scalar");
    if(!c.initialState.empty()) phase=d.restore(c.initialState/"damage.gf","scalar");
    for(int i=0;i<phase.Size();++i) require(phase[i]>=0 && phase[i]<=1,"Invalid initial damage");
    for(int attr:c.seeds) for(int i:d.boundaryNodes.at(attr)) phase[i]=1.;
    auto u=zeros(d.dofs()), load=d.forces(c);
    if(!c.initialState.empty()) u=d.restore(c.initialState/"displacement.gf","vector");
    double worst=0.,worstKkt=0.,crack=0.,elastic=0.;
    int alternate=0,linear=0;
    std::vector<std::vector<double>> records;
    for(const auto& step:c.steps) {
        const Field lower(phase);
        const auto fixed=d.prescribed(c,step.factor);
        Field f(load); f*=step.factor;
        bool converged=false;
        for(int iter=1;iter<=c.maxIterations;++iter) {
            auto k=degraded(d,c,u,phase);
            u=solveLinear(*k,f,fixed,c.tolerance,linear);
            PhaseEquation eq(d,c,u,phase);
            for(int activeIter=0;;++activeIter) {
                Constraints active;
                if(phaseKkt(eq,phase,lower,active)<=c.tolerance) break;
                require(activeIter<c.maxIterations,"Damage active set failed to converge");
                auto target=solveLinear(eq.a,eq.b,active,c.tolerance,linear);
                auto grad=zeros(d.nodes()); eq.a.Mult(phase,grad); grad-=eq.b;
                for(int i=0;i<phase.Size();++i) target[i]=std::clamp(target[i],lower[i],1.)-phase[i];
                double slope=mfem::InnerProduct(grad,target);
                if(slope>=0.) {
                    for(int i=0;i<phase.Size();++i) target[i]=std::clamp(
                        phase[i]-grad[i]/eq.a.GetRowNorml1(i),lower[i],1.)-phase[i];
                    slope=mfem::InnerProduct(grad,target);
                }
                auto curvature=zeros(d.nodes()); eq.a.Mult(target,curvature);
                const double denominator=mfem::InnerProduct(target,curvature);
                require(slope<0. && denominator>0.,"No descent for the bounded damage functional");
                phase.Add(std::min(1.,-slope/denominator),target);
            }
            for(int i=0;i<phase.Size();++i) phase[i]=std::clamp(phase[i],lower[i],1.);
            auto updated=degraded(d,c,u,phase);
            Field internal(d.dofs()); updated->Mult(u,internal);
            const double scale=std::max({f.Norml2(),internal.Norml2(),1.e-30});
            internal-=f;
            const double res=rowNorm(internal,fixed)/scale;
            Constraints active;
            const double kkt=phaseKkt(eq,phase,lower,active);
            ++alternate;
            if(res<=c.tolerance && kkt<=c.tolerance) {
                PhaseEquation accepted(d,c,u,phase);
                elastic=accepted.elastic; crack=accepted.crack;
                worst=std::max(worst,res); worstKkt=std::max(worstKkt,kkt);
                records.push_back({step.time,step.factor,double(iter),phase.Min(),phase.Max(),crack,elastic,res,kkt});
                converged=true; break;
            }
        }
        require(converged,"Staggered fracture equilibrium failed to converge");
    }
    d.save(out.file("displacement.gf"),u,"vector"); d.save(out.file("damage.gf"),phase,"scalar");
    saveTable(out.file("fracture.csv"),"time_s,factor,iterations,min_damage,max_damage,crack_J,elastic_J,relative_residual,projected_KKT",records);
    return {{"staggeredIterations",alternate},{"linearIterations",linear},{"maxDamage",phase.Max()},
            {"crackEnergyJ",crack},{"strainEnergyJ",elastic},{"relativeResidual",worst},{"projectedKKT",worstKkt}};
}
}

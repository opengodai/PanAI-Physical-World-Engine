#include "contact.hpp"
#include <algorithm>
#include <cmath>
#include <fstream>
#include <iomanip>
#include <limits>

namespace cae {
namespace {
struct Response {
    Tensor stress{}, inverseT{}, cauchy{};
    double jacobian=1., energy=0., logTerm=0.;
};
struct PlasticState { Tensor strain{}; double equivalent=0.; };
using History=std::vector<std::vector<PlasticState>>;
struct ReturnMap {
    PlasticState state;
    Tensor direction{};
    double shearFraction=1.,consistent=0.;
};
ReturnMap radialReturn(Response& s,Tensor grad,const Material& m,const Plasticity& law,const PlasticState& old) {
    ReturnMap map; map.state=old;
    auto elastic=symmetric(grad);
    const double volumetric=trace(elastic),mu=m.shear();
    Tensor trial{};
    for(int i=0;i<3;++i) for(int j=0;j<3;++j) {
        elastic[i][j]-=old.strain[i][j];
        trial[i][j]=2*mu*(elastic[i][j]-(i==j ? volumetric/3. : 0.));
    }
    const double q=std::sqrt(1.5*inner(trial,trial));
    const double excess=q-(law.yield+law.hardening*old.equivalent);
    if(excess>0.) {
        const double increment=excess/(3*mu+law.hardening);
        map.shearFraction=1.-3*mu*increment/q;
        map.consistent=9*mu*mu*(1./(3*mu+law.hardening)-increment/q);
        map.state.equivalent+=increment;
        for(int i=0;i<3;++i) {
            map.direction[i]=times(trial[i],1./q);
            map.state.strain[i]=plus(old.strain[i],map.direction[i],1.5*increment);
            elastic[i]=plus(elastic[i],map.direction[i],-1.5*increment);
        }
    }
    for(int i=0;i<3;++i) {
        s.stress[i]=times(trial[i],map.shearFraction);
        s.stress[i][i]+=m.bulk()*volumetric;
    }
    s.cauchy=s.stress; s.energy=.5*inner(s.stress,elastic);
    return map;
}
struct Inverted : std::runtime_error { Inverted():std::runtime_error("Nonpositive deformation Jacobian"){} };
Response materialResponse(Tensor grad,const Material& m,bool nonlinear) {
    Response v;
    const double mu=m.shear(), lambda=m.lambda();
    if(!nonlinear) {
        const auto eps=symmetric(grad);
        for(int i=0;i<3;++i) for(int j=0;j<3;++j)
            v.stress[i][j]=2*mu*eps[i][j]+(i==j ? lambda*trace(eps) : 0.);
        v.energy=.5*inner(eps,v.stress);
        v.cauchy=v.stress;
        return v;
    }
    for(int i=0;i<3;++i) grad[i][i]+=1.;
    v.jacobian=dot(grad[0],cross(grad[1],grad[2]));
    if(!(v.jacobian>1.e-12) || !std::isfinite(v.jacobian)) throw Inverted();
    const double logJ=std::log(v.jacobian);
    v.logTerm=lambda*logJ-mu;
    v.energy=mu*.5*(inner(grad,grad)-3.)-mu*logJ+.5*lambda*logJ*logJ;
    for(int i=0;i<3;++i) {
        v.inverseT[i]=times(cross(grad[(i+1)%3],grad[(i+2)%3]),1./v.jacobian);
        v.stress[i]=plus(times(grad[i],mu),v.inverseT[i],v.logTerm);
    }
    for(int i=0;i<3;++i) for(int j=0;j<3;++j) v.cauchy[i][j]=dot(v.stress[i],grad[j])/v.jacobian;
    return v;
}
struct Assembly {
    Field internal;
    std::unique_ptr<Matrix> tangent;
    double energy=0., minJ=std::numeric_limits<double>::infinity();
    std::array<Field,6> stress;
    std::vector<ContactState> contact;
    History plastic;
    double dissipation=0.,hardening=0.;
    Assembly(const Domain& d,bool build):internal(zeros(d.dofs())) {
        if(build) tangent=std::make_unique<Matrix>(d.dofs());
        for(auto& f:stress) f=zeros(d.cells.size());
    }
};
Assembly assemble(const Domain& d,const Case& c,const Field& u,const std::vector<ContactPoint>& contacts,
                  const History& previous,bool build) {
    const bool nonlinear=c.law=="neo-hookean";
    Assembly a(d,build);
    if(!previous.empty()) a.plastic=previous;
    for(size_t eid=0;eid<d.cells.size();++eid) {
        const auto& e=d.cells[eid]; const auto& m=c.materials.at(e.attribute);
        for(size_t g=0;g<e.points.size();++g) {
            const auto& q=e.points[g]; auto grad=gradient(e,q,u);
            auto s=materialResponse(grad,m,nonlinear);
            ReturnMap plastic;
            if(auto p=c.plastic.find(e.attribute);p!=c.plastic.end()) {
                plastic=radialReturn(s,grad,m,p->second,previous.at(eid).at(g));
                a.plastic[eid][g]=plastic.state;
                const double ep=plastic.state.equivalent;
                a.dissipation+=q.weight*p->second.yield*ep;
                a.hardening+=.5*q.weight*p->second.hardening*ep*ep;
            }
            a.energy+=s.energy*q.weight; a.minJ=std::min(s.jacobian,a.minJ);
            int h=0;
            for(int i=0;i<3;++i) for(int j=i;j<3;++j) a.stress[h++][eid]+=q.weight*s.cauchy[i][j]/e.volume;
            for(size_t l=0;l<e.nodes.size();++l) {
                Vec ga=q.grad[l];
                for(int i=0;i<3;++i) a.internal[3*e.nodes[l]+i]+=q.weight*dot(s.stress[i],ga);
                if(!build) continue;
                for(size_t k=0;k<e.nodes.size();++k) {
                    Vec gb=q.grad[k];
                    for(int i=0;i<3;++i) for(int j=0;j<3;++j) {
                        double elastic=m.shear()*(i==j ? dot(ga,gb) : 0.);
                        if(nonlinear) elastic+=m.lambda()*dot(s.inverseT[i],ga)*dot(s.inverseT[j],gb)
                                               -s.logTerm*dot(s.inverseT[j],ga)*dot(s.inverseT[i],gb);
                        else {
                            const double mu=m.shear()*plastic.shearFraction;
                            elastic=(i==j ? mu*dot(ga,gb) : 0.)+(m.bulk()-2.*mu/3.)*ga[i]*gb[j]+mu*ga[j]*gb[i]
                                    -plastic.consistent*dot(plastic.direction[i],ga)*dot(plastic.direction[j],gb);
                        }
                        a.tangent->Add(3*e.nodes[l]+i,3*e.nodes[k]+j,q.weight*elastic);
                    }
                }
            }
        }
    }
    for(const auto& p:contacts) a.contact.push_back(contactForce(p,u,a.internal,a.tangent.get()));
    if(build) a.tangent->Finalize(0);
    return a;
}
}
Report solid(const std::string&,Domain& d,const Case& c,panai::StagedDirectory& out) {
    auto u=zeros(d.dofs()), load=d.forces(c);
    auto contacts=contactSurface(d,c.contacts);
    std::vector<std::vector<double>> history;
    int newton=0,linear=0;
    double maxResidual=0.;
    Assembly accepted(d,false);
    History previous;
    if(c.law=="j2") for(const auto& e:d.cells) previous.emplace_back(e.points.size());
    if(!c.initialState.empty()) {
        u=d.restore(c.initialState/"displacement.gf","vector");
        if(!previous.empty() || !contacts.empty()) {
            std::ifstream saved(c.initialState/"material-state.txt");
            size_t elements=0,faces=0; std::string header;
            require(bool(saved>>header>>elements>>faces) && header=="PANAI_MATERIAL_V1" &&
                    elements==previous.size() && faces==contacts.size(),"Incompatible integration-point history");
            auto read=[&](double& x){ require(bool(saved>>x) && std::isfinite(x),"Invalid integration-point component"); };
            for(auto& cell:previous) for(auto& p:cell) {
                read(p.equivalent); require(p.equivalent>=0.,"Negative accumulated plastic strain");
                for(auto& row:p.strain) for(auto& v:row) read(v);
            }
            for(auto& point:contacts) {
                for(double& v:point.lastRelative) read(v);
                for(double& v:point.lastShear) read(v);
            }
            saved>>std::ws; require(saved.eof(),"Extra integration-point history records");
        }
    }
    for(const auto& step:c.steps) {
        const auto bc=d.prescribed(c,step.factor);
        auto homogeneous=bc;
        for(auto& [i,v]:homogeneous) { u[i]=v; v=0.; }
        Field rhs(load); rhs*=step.factor;
        double scale=rhs.Norml2();
        for(int iteration=0;;++iteration) {
            auto a=assemble(d,c,u,contacts,previous,true);
            Field residual(rhs); residual-=a.internal;
            const double error=rowNorm(residual,bc);
            if(iteration==0) scale=std::max({scale,error,a.internal.Norml2(),1.e-30});
            if(error<=c.tolerance*scale) {
                maxResidual=std::max(maxResidual,error/scale);
                history.push_back({step.time,step.factor,double(iteration),error/scale,a.energy,a.minJ});
                accepted=std::move(a);
                break;
            }
            require(iteration<c.maxIterations,"Newton iteration limit reached");
            const auto delta=solveLinear(*a.tangent,residual,homogeneous,c.tolerance,linear,true);
            bool improved=false;
            for(double alpha=1.;alpha>=1./65536.;alpha*=.5) {
                Field trial(u); trial.Add(alpha,delta);
                try {
                    auto check=assemble(d,c,trial,contacts,previous,false);
                    check.internal-=rhs;
                    if(rowNorm(check.internal,bc)<error*(1.-1.e-4*alpha)) {
                        u=trial; improved=true; break;
                    }
                } catch(const Inverted&) { /* backtrack before applying an inverted trial */ }
            }
            require(improved,"Newton line search failed to reduce equilibrium residual");
            ++newton;
        }
        for(size_t i=0;i<contacts.size();++i) {
            contacts[i].lastRelative=accepted.contact[i].relative;
            contacts[i].lastShear=accepted.contact[i].shear;
        }
        previous=accepted.plastic;
    }
    d.save(out.file("displacement.gf"),u,"vector");
    std::array<const char*,6> labels={"xx","xy","xz","yy","yz","zz"};
    for(size_t i=0;i<6;++i) d.save(out.file(std::string("stress-")+labels[i]+".gf"),accepted.stress[i],"cell");
    auto reaction=accepted.internal; reaction.Add(-c.steps.back().factor,load);
    d.save(out.file("reaction.gf"),reaction,"vector");
    double maxPlastic=0.;
    if(!previous.empty() || !contacts.empty()) {
        std::ofstream saved(out.file("material-state.txt"));
        saved.exceptions(std::ios::failbit|std::ios::badbit);
        saved<<std::setprecision(17)<<"PANAI_MATERIAL_V1 "<<previous.size()<<' '<<contacts.size()<<'\n';
        for(const auto& cell:previous) for(const auto& p:cell) {
            saved<<p.equivalent;
            for(const auto& row:p.strain) for(double v:row) saved<<' '<<v;
            saved<<'\n';
        }
        for(const auto& point:contacts) {
            for(double v:point.lastRelative) saved<<v<<' ';
            for(double v:point.lastShear) saved<<v<<' ';
            saved<<'\n';
        }
        saved.close();
    }
    if(!previous.empty()) {
        auto field=zeros(d.cells.size());
        for(size_t e=0;e<d.cells.size();++e) for(size_t q=0;q<d.cells[e].points.size();++q) {
            double ep=previous[e][q].equivalent;
            maxPlastic=std::max(maxPlastic,ep);
            field[e]+=d.cells[e].points[q].weight/d.cells[e].volume*ep;
        }
        d.save(out.file("equivalent-plastic-strain.gf"),field,"cell");
    }
    saveTable(out.file("iterations.csv"),"time_s,factor,newton,relative_residual,strain_energy_J,min_J",history);
    double normalForce=0.,maxPenetration=0.,shear=0.;
    if(!contacts.empty()) {
        std::vector<std::vector<double>> surface;
        for(size_t i=0;i<contacts.size();++i) {
            const auto& p=contacts[i]; const auto& s=accepted.contact[i];
            normalForce+=p.area*s.pressure; shear+=p.area*norm(s.shear);
            maxPenetration=std::max(maxPenetration,-s.gap);
            surface.push_back({double(i),p.area,s.gap,s.pressure,s.shear[0],s.shear[1],s.shear[2]});
        }
        saveTable(out.file("contact.csv"),"point,area_m2,gap_m,pressure_Pa,shear_x_Pa,shear_y_Pa,shear_z_Pa",surface);
    }
    return {{"newtonIterations",newton},{"linearIterations",linear},{"relativeResidual",maxResidual},
            {"plasticDissipationJ",accepted.dissipation},{"hardeningEnergyJ",accepted.hardening},
            {"maxEquivalentPlasticStrain",maxPlastic},
            {"strainEnergyJ",accepted.energy},{"minJacobian",accepted.minJ},{"maxAbsDisplacementM",u.Normlinf()},
            {"normalForceN",normalForce},{"tangentialForceNormSumN",shear},{"maxPenetrationM",maxPenetration}};
}
}

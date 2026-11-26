#include "contact.hpp"
#include <algorithm>
#include <cmath>
#include <limits>

namespace cae {
namespace {
struct Facet {
    std::vector<int> node;
    Vec origin,edgeU,edgeV,twist,centre,low,high;
    bool project(Vec x,std::array<double,4>& weight,Vec& normal,double& gap) const {
        double u=.5,v=.5;
        for(int iteration=0;iteration<32;++iteration) {
            const auto position=plus(plus(plus(origin,edgeU,u),edgeV,v),twist,u*v);
            const Vec delta=plus(x,position,-1),gu=plus(edgeU,twist,v),gv=plus(edgeV,twist,u);
            const double aa=dot(gu,gu),bb=dot(gv,gv),ab=dot(gu,gv),den=aa*bb-ab*ab;
            if(!(den>0)) return false;
            const double du=(bb*dot(delta,gu)-ab*dot(delta,gv))/den;
            const double dv=(aa*dot(delta,gv)-ab*dot(delta,gu))/den;
            if(std::max(std::abs(du),std::abs(dv))<1.e-12) {
                weight=node.size()==3 ? std::array<double,4>{1-u-v,u,v,0.}
                                      : std::array<double,4>{(1-u)*(1-v),u*(1-v),u*v,(1-u)*v};
                if(*std::min_element(weight.begin(),weight.end()) < -1.e-9) return false;
                normal=cross(gu,gv);
                normal=times(normal,(dot(normal,plus(position,centre,-1))>=0 ? 1. : -1.)/norm(normal));
                gap=dot(delta,normal);
                return true;
            }
            u+=du; v+=dv;
        }
        return false;
    }
};
std::vector<Facet> facets(const Domain& d,int attr) {
    std::vector<Facet> facets;
    for(const auto& f:d.faces) if(f.attribute==attr) {
        const auto& cell=d.cells.at(f.owner);
        Vec centre{};
        for(int node:cell.nodes) centre=plus(centre,d.coordinates[node],1./cell.nodes.size());
        Facet t{};
        t.node=f.nodes; t.centre=centre; t.origin=d.coordinates[f.nodes[0]]; t.low=t.high=t.origin;
        t.edgeU=plus(d.coordinates[f.nodes[1]],t.origin,-1);
        t.edgeV=plus(d.coordinates[f.nodes.back()],t.origin,-1);
        if(f.nodes.size()==4) t.twist=plus(plus(d.coordinates[f.nodes[2]],d.coordinates[f.nodes[1]],-1),t.edgeV,-1);
        for(int n:f.nodes) for(int k=0;k<3;++k) {
            t.low[k]=std::min(t.low[k],d.coordinates[n][k]); t.high[k]=std::max(t.high[k],d.coordinates[n][k]);
        }
        facets.push_back(std::move(t));
    }
    require(!facets.empty(),"Master boundary is empty");
    return facets;
}
}
std::vector<ContactPoint> contactSurface(const Domain& d,const std::vector<Contact>& pairs) {
    std::vector<ContactPoint> points;
    for(const auto& p:pairs) {
        require(d.boundaryNodes.count(p.slave),"Missing slave boundary");
        const auto master=p.master ? facets(d,p.master) : std::vector<Facet>{};
        size_t start=points.size();
        for(const auto& f:d.faces) if(f.attribute==p.slave) for(const auto& q:f.points) {
            ContactPoint pt{};
            pt.area=q.weight; pt.kn=p.kn; pt.kt=p.kt; pt.friction=p.friction;
            Vec x{};
            for(size_t a=0;a<f.nodes.size();++a) {
                x=plus(x,d.coordinates[f.nodes[a]],q.shape[a]);
                pt.trace[f.nodes[a]]+=q.shape[a];
            }
            if(!p.master) {
                pt.normal=p.normal; pt.gap0=dot(x,pt.normal)-p.offset;
            } else {
                const Facet* best=nullptr;
                std::array<double,4> shape{};
                double nearest=std::numeric_limits<double>::infinity();
                for(const auto& t:master) {
                    bool close=true;
                    for(int j=0;j<3;++j) close=close && x[j]>=t.low[j]-p.search && x[j]<=t.high[j]+p.search;
                    Vec normal; double gap; std::array<double,4> weights{};
                    if(!close || !t.project(x,weights,normal,gap) || std::abs(gap)>p.search || std::abs(gap)>=nearest) continue;
                    best=&t; shape=weights; nearest=std::abs(gap); pt.gap0=gap; pt.normal=normal;
                }
                if(!best) continue; // Outside the reference overlap.
                for(size_t i=0;i<best->node.size();++i) pt.trace[best->node[i]]-=shape[i];
            }
            points.push_back(std::move(pt));
        }
        require(points.size()>start,"No contact integration points map onto the opposing surface");
    }
    return points;
}
ContactState contactForce(const ContactPoint& p,const Field& u,Field& r,Matrix* tangent) {
    ContactState s;
    for(const auto& [n,w]:p.trace) for(int i=0;i<3;++i) s.relative[i]+=w*u[3*n+i];
    s.gap=p.gap0+dot(p.normal,s.relative);
    if(s.gap>=0.) return s;
    s.pressure=-p.kn*s.gap;
    Vec slip=plus(s.relative,p.lastRelative,-1);
    slip=plus(slip,p.normal,-dot(slip,p.normal));
    const double oldGap=p.gap0+dot(p.normal,p.lastRelative);
    // Accumulate tangential slip only during the closed portion of the increment.
    const double fraction=oldGap>0 ? -s.gap/(oldGap-s.gap) : 1.;
    const double slope=oldGap>0 ? -oldGap/((oldGap-s.gap)*(oldGap-s.gap)) : 0.;
    const Vec trial=plus(p.lastShear,slip,p.kt*fraction);
    const double trialNorm=norm(trial), limit=p.friction*s.pressure;
    const bool sliding=trialNorm>limit;
    const Vec direction=trialNorm>0 ? times(trial,1./trialNorm) : Vec{};
    s.shear=sliding ? times(direction,limit) : trial;
    const Vec force=plus(s.shear,p.normal,-s.pressure);
    for(const auto& [a,wa]:p.trace) for(int i=0;i<3;++i) r[3*a+i]+=p.area*wa*force[i];
    if(!tangent) return s;
    Tensor local{};
    for(int i=0;i<3;++i) for(int j=0;j<3;++j) {
        const double nn=p.normal[i]*p.normal[j], proj=(i==j)-nn;
        local[i][j]=p.kn*nn;
        if(p.friction>0.) {
            double derivative=p.kt*(fraction*proj+slip[i]*slope*p.normal[j]);
            if(sliding) {
                const double projected=p.kt*(fraction*direction[j]+dot(direction,slip)*slope*p.normal[j]);
                derivative=(derivative-direction[i]*projected)*limit/trialNorm
                           -p.friction*p.kn*direction[i]*p.normal[j];
            }
            local[i][j]+=derivative;
        }
    }
    for(const auto& [a,wa]:p.trace) for(const auto& [b,wb]:p.trace)
        for(int i=0;i<3;++i) for(int j=0;j<3;++j) tangent->Add(3*a+i,3*b+j,p.area*wa*wb*local[i][j]);
    return s;
}
}

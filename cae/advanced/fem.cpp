#include "model.hpp"
#include <algorithm>
#include <cmath>
#include <fstream>
#include <iomanip>
#include <numeric>
#include <set>
#include <sstream>
#ifdef _OPENMP
#include <omp.h>
#endif

namespace cae {
double dot(Vec a, Vec b) { return a[0]*b[0]+a[1]*b[1]+a[2]*b[2]; }
double norm(Vec a) { return std::sqrt(dot(a,a)); }
Vec times(Vec v, double s) { for (double& x : v) x *= s; return v; }
Vec plus(Vec a, Vec b, double scale) { for (int i=0;i<3;++i) a[i]+=scale*b[i]; return a; }
Vec cross(Vec a, Vec b) { return {a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]}; }
Field zeros(int n) { Field f(n); f=0.; return f; }
Tensor symmetric(const Tensor& a) {
    Tensor out{};
    for (int i=0;i<3;++i) for (int j=0;j<3;++j) out[i][j]=.5*(a[i][j]+a[j][i]);
    return out;
}
double trace(const Tensor& a) { return a[0][0]+a[1][1]+a[2][2]; }
double inner(const Tensor& a, const Tensor& b) { return dot(a[0],b[0])+dot(a[1],b[1])+dot(a[2],b[2]); }
Tensor gradient(const Cell& e, const Point& q, const Field& u) {
    Tensor grad{};
    for (size_t a=0; a<e.nodes.size(); ++a) for (int i=0; i<3; ++i)
        grad[i] = plus(grad[i], q.grad[a], u[3*e.nodes[a]+i]);
    return grad;
}
namespace {
int requestedThreads=1,observedThreads=0;
class SparseProduct : public mfem::Operator {
    const Matrix& matrix;
public:
    explicit SparseProduct(const Matrix& a):mfem::Operator(a.Height()),matrix(a) {}
    void Mult(const Field& x,Field& y) const override {
        const int* row=matrix.GetI();
        const int* col=matrix.GetJ();
        const double* data=matrix.GetData();
        const double* in=x.HostRead(); double* out=y.HostWrite();
#ifdef _OPENMP
        #pragma omp parallel if(requestedThreads>1) num_threads(requestedThreads)
        {
        #pragma omp single
        observedThreads=std::max(observedThreads,omp_get_num_threads());
        #pragma omp for schedule(static)
#else
        observedThreads=1;
#endif
        for(int i=0;i<height;++i) {
            double sum=0.;
            for(int k=row[i];k<row[i+1];++k) sum+=data[k]*in[col[k]];
            out[i]=sum;
        }
#ifdef _OPENMP
        }
#endif
    }
};
std::vector<Point> quadrature(const mfem::FiniteElement& fe, mfem::ElementTransformation& t, bool volume) {
    std::vector<Point> result;
    const bool simplex = fe.GetGeomType()==mfem::Geometry::TETRAHEDRON || fe.GetGeomType()==mfem::Geometry::TRIANGLE;
    const auto& rule = mfem::IntRules.Get(fe.GetGeomType(), simplex ? 2 : 3);
    mfem::Vector shape(fe.GetDof());
    mfem::DenseMatrix grad(fe.GetDof(),3);
    for (int i=0; i<rule.GetNPoints(); ++i) {
        const auto& ip=rule.IntPoint(i);
        t.SetIntPoint(&ip);
        if (volume) require(t.Jacobian().Det()>0,"Inverted volume element");
        Point p{};
        p.weight=finite(t.Weight()*ip.weight,"quadrature weight");
        require(p.weight>0,"Degenerate element or nonpositive quadrature rule");
        fe.CalcShape(ip,shape);
        p.shape.assign(shape.GetData(),shape.GetData()+shape.Size());
        if (volume) {
            fe.CalcPhysDShape(t,grad);
            for (int a=0; a<grad.Height(); ++a) p.grad.push_back({grad(a,0),grad(a,1),grad(a,2)});
        }
        result.push_back(std::move(p));
    }
    return result;
}
void prescribe(Constraints& bc, int i, double x) {
    auto [it,inserted]=bc.emplace(i,x);
    require(inserted || it->second==x,"Conflicting boundary values on shared node");
}
}
void configureThreads(int requested) {
#ifndef _OPENMP
    require(requested==1,"This build has no OpenMP sparse operator");
#endif
    requestedThreads=requested;
}
int measuredThreads() { return observedThreads; }
Domain::Domain(const Case& c)
    : mesh(c.mesh.string().c_str(),1,1,false), scalar(&mesh,&h1),
      vector(&mesh,&h1,3,mfem::Ordering::byVDIM), cellSpace(&mesh,&l2) {
    require(mesh.Dimension()==3 && mesh.SpaceDimension()==3 && mesh.GetNE()>0 &&
            !mesh.Nonconforming() && nodes()==mesh.GetNV(),"Expected a conforming 3D P1/Q1 volume mesh");
    require(!mesh.GetNodes() || mesh.GetNodes()->FESpace()->GetMaxElementOrder()==1,
            "Advanced kernels require first-order mesh geometry");
    if(c.meshScale!=1.) {
        Field coords; mesh.GetNodes(coords); coords*=c.meshScale; mesh.SetNodes(coords);
    }
    coordinates.resize(nodes());
    mfem::Array<int> ids;
    for (int v=0; v<mesh.GetNV(); ++v) {
        scalar.GetVertexDofs(v,ids);
        Vec x{}; mesh.GetNode(ids[0],x.data());
        coordinates.at(ids[0])={finite(x[0],"x"),finite(x[1],"y"),finite(x[2],"z")};
    }
    std::set<int> used;
    for (int i=0;i<mesh.GetNE();++i) {
        const auto geom=mesh.GetElementBaseGeometry(i);
        require(geom==mfem::Geometry::TETRAHEDRON || geom==mfem::Geometry::CUBE,"Expected tetrahedra or hexahedra");
        scalar.GetElementDofs(i,ids);
        Cell e{};
        e.nodes.assign(ids.begin(),ids.end());
        e.attribute=mesh.GetAttribute(i);
        require(c.materials.count(e.attribute),"Missing material for volume "+std::to_string(e.attribute));
        used.insert(e.attribute);
        e.points=quadrature(*scalar.GetFE(i),*mesh.GetElementTransformation(i),true);
        for (const auto& q:e.points) e.volume+=q.weight;
        cells.push_back(std::move(e));
    }
    require(used.size()==c.materials.size(),"Unused material attribute");
    for (int i=0; i<mesh.GetNBE(); ++i) {
        scalar.GetBdrElementDofs(i,ids);
        Face face{};
        face.nodes.assign(ids.begin(),ids.end());
        face.attribute=mesh.GetBdrAttribute(i);
        int info;
        mesh.GetBdrElementAdjacentElement(i,face.owner,info);
        face.points=quadrature(*scalar.GetBE(i),*mesh.GetBdrElementTransformation(i),false);
        auto& b=boundaryNodes[face.attribute];
        b.insert(b.end(),ids.begin(),ids.end());
        faces.push_back(std::move(face));
    }
    for (auto& [attr,idsOnBoundary]:boundaryNodes) {
        std::sort(idsOnBoundary.begin(),idsOnBoundary.end());
        idsOnBoundary.erase(std::unique(idsOnBoundary.begin(),idsOnBoundary.end()),idsOnBoundary.end());
    }
    for (const auto& bc:c.supports) require(boundaryNodes.count(bc.boundary),"Unknown displacement boundary");
    for (const auto& f:c.tractions) require(boundaryNodes.count(f.attribute),"Unknown traction boundary");
    for (const auto& f:c.body) require(used.count(f.attribute),"Unknown body force volume");
    for (const auto& [attr,x]:c.temperatures) require(boundaryNodes.count(attr),"Unknown temperature boundary");
    for (const auto& [attr,x]:c.heatFlux) require(boundaryNodes.count(attr),"Unknown heat flux boundary");
    for (const auto& [attr,x]:c.heat) require(used.count(attr),"Unknown heat source volume");
    for (int attr:c.seeds) require(boundaryNodes.count(attr),"Unknown crack boundary");
}
Constraints Domain::prescribed(const Case& c, double factor) const {
    Constraints bc;
    for (const auto& s:c.supports) for (int n:boundaryNodes.at(s.boundary))
        prescribe(bc,3*n+s.axis,factor*s.value);
    return bc;
}
void Domain::checkStaticSupports(const Case& c) const {
    // Independent translations/rotations of each disconnected reference body.
    std::vector<int> parent(nodes());
    std::iota(parent.begin(),parent.end(),0);
    auto root=[&](int i) {
        while(parent[i]!=i) { parent[i]=parent[parent[i]]; i=parent[i]; }
        return i;
    };
    for(const auto& e:cells) for(int n:e.nodes) parent[root(n)]=root(e.nodes.front());
    struct Body {
        Vec centre{};
        double radius=0.;
        int count=0;
        std::vector<std::array<double,6>> basis;
    };
    std::map<int,Body> bodies;
    for(int n=0;n<nodes();++n) {
        auto& body=bodies[root(n)]; ++body.count; body.centre=plus(body.centre,coordinates[n]);
    }
    for(auto& [id,b]:bodies) b.centre=times(b.centre,1./b.count);
    for(int n=0;n<nodes();++n) {
        auto& b=bodies[root(n)]; b.radius=std::max(b.radius,norm(plus(coordinates[n],b.centre,-1)));
    }
    for(const auto& [dof,value]:prescribed(c,1.)) {
        int n=dof/3,axis=dof%3; auto& b=bodies.at(root(n));
        if(b.basis.size()==6) continue;
        require(b.radius>0,"Isolated unconstrained vertex");
        Vec dir{}; dir[axis]=1.;
        Vec angular=times(cross(plus(coordinates[n],b.centre,-1),dir),1./b.radius);
        std::array<double,6> row{dir[0],dir[1],dir[2],angular[0],angular[1],angular[2]};
        for(const auto& v:b.basis) {
            double projection=std::inner_product(v.begin(),v.end(),row.begin(),0.);
            for(int j=0;j<6;++j) row[j]-=projection*v[j];
        }
        double length=std::sqrt(std::inner_product(row.begin(),row.end(),row.begin(),0.));
        if(length>1.e-10) { for(double& v:row) v/=length; b.basis.push_back(row); }
    }
    for(const auto& [id,b]:bodies) require(b.basis.size()==6,"Unrestrained rigid motion in a static body");
}
Field Domain::forces(const Case& c) const {
    auto f=zeros(dofs());
    auto add=[&](const auto& element,Vec value) {
        for (const auto& q:element.points) for (size_t a=0; a<element.nodes.size(); ++a)
            for (int j=0;j<3;++j) f[3*element.nodes[a]+j]+=q.weight*q.shape[a]*value[j];
    };
    for (const auto& load:c.tractions) for (const auto& face:faces)
        if (face.attribute==load.attribute) add(face,load.value);
    for (const auto& load:c.body) for (const auto& e:cells)
        if (e.attribute==load.attribute) add(e,load.value);
    if (!c.nodalLoad.empty()) {
        std::ifstream stream(c.nodalLoad);
        require(bool(stream),"Cannot open nodal force file");
        int n;
        std::set<int> seen;
        while (stream>>std::ws && stream.peek()!=EOF) {
            Vec v{};
            require(bool(stream>>n>>v[0]>>v[1]>>v[2]) && n>=0 && n<nodes() && seen.insert(n).second,
                    "Invalid or duplicate nodal force");
            for(int j=0;j<3;++j) f[3*n+j]+=finite(v[j],"nodal force");
        }
    }
    return f;
}
Field Domain::restore(const fs::path& path, const std::string& type) {
    auto& space=type=="vector" ? vector : (type=="cell" ? cellSpace : scalar);
    std::ifstream in(path);
    require(bool(in),"Cannot open field "+path.filename().string());
    mfem::GridFunction stored(&mesh,in);
    require(in && stored.Size()==space.GetVSize() && stored.FESpace()->GetVDim()==space.GetVDim() &&
            stored.FESpace()->GetOrdering()==space.GetOrdering() &&
            std::string(stored.FESpace()->FEColl()->Name())==space.FEColl()->Name(),"Incompatible field space");
    Field result(stored);
    for (int i=0;i<result.Size();++i) finite(result[i],"field value");
    return result;
}
void Domain::save(const fs::path& path, const Field& values, const std::string& type) {
    auto& space=type=="vector" ? vector : (type=="cell" ? cellSpace : scalar);
    require(space.GetVSize()==values.Size(),"Wrong field dimension");
    mfem::GridFunction gf(&space);
    gf=values;
    {
        std::ofstream out(path);
        out.exceptions(std::ios::failbit|std::ios::badbit);
        out<<std::setprecision(17); gf.Save(out); out.close();
    }
    auto restored=restore(path,type);
    for (int i=0;i<values.Size();++i) require(values[i]==restored[i],"Field changed on readback");
}
std::unique_ptr<Matrix> stiffness(const Domain& d, const Case& c) {
    auto k=std::make_unique<Matrix>(d.dofs());
    for (const auto& e:d.cells) {
        const auto& m=c.materials.at(e.attribute);
        for (const auto& q:e.points) for (size_t a=0;a<e.nodes.size();++a) for (size_t b=0;b<e.nodes.size();++b) {
            const Vec ga=q.grad[a],gb=q.grad[b];
            for (int i=0;i<3;++i) for (int j=0;j<3;++j)
                k->Add(3*e.nodes[a]+i,3*e.nodes[b]+j,q.weight*(m.lambda()*ga[i]*gb[j]+
                       m.shear()*(ga[j]*gb[i]+(i==j ? dot(ga,gb) : 0.))));
        }
    }
    k->Finalize(0);
    return k;
}
std::unique_ptr<Matrix> mass(const Domain& d, const Case& c) {
    auto m=std::make_unique<Matrix>(d.dofs());
    for (const auto& e:d.cells) for (const auto& q:e.points)
        for (size_t a=0;a<e.nodes.size();++a) for (size_t b=0;b<e.nodes.size();++b)
            for(int i=0;i<3;++i) m->Add(3*e.nodes[a]+i,3*e.nodes[b]+i,
                c.materials.at(e.attribute).density*q.weight*q.shape[a]*q.shape[b]);
    m->Finalize(0);
    return m;
}
double rowNorm(const Field& r, const Constraints& fixed) {
    auto free=r;
    for(const auto& [i,value]:fixed) free[i]=0.;
    return finite(free.Norml2(),"residual");
}
Field solveLinear(const Matrix& a,const Field& b,const Constraints& bc,double tol,int& iterations,bool nonsym) {
    // Restriction to free DOFs works for nonsymmetric tangents as well as SPD forms.
    std::vector<int> rows(b.Size(),-1);
    auto x=zeros(b.Size());
    for (const auto& [i,v]:bc) x[i]=v;
    int count=0;
    for(int i=0;i<b.Size();++i) if(!bc.count(i)) rows[i]=count++;
    if(!count) return x;
    Matrix reduced(count);
    Field rhs(count), scaling(count);
    for(int i=0;i<b.Size();++i) {
        if(rows[i]<0) continue;
        double value=b[i];
        for (int k=a.GetI()[i];k<a.GetI()[i+1];++k) {
            int j=a.GetJ()[k];
            if(rows[j]<0) value-=a.GetData()[k]*x[j];
            else reduced.Add(rows[i],rows[j],a.GetData()[k]);
        }
        rhs[rows[i]]=value;
    }
    reduced.Finalize(0);
    reduced.GetDiag(scaling);
    for(int i=0;i<count;++i) {
        require(finite(scaling[i],"diagonal")>0,"Unconstrained or unstable tangent diagonal");
        scaling[i]=1./std::sqrt(scaling[i]);
    }
    // Symmetric equilibration keeps different material scales and essential values out of the residual norm.
    for(int i=0;i<count;++i) {
        rhs[i]*=scaling[i];
        for(int k=reduced.GetI()[i];k<reduced.GetI()[i+1];++k)
            reduced.GetData()[k]*=scaling[i]*scaling[reduced.GetJ()[k]];
    }
    auto y=zeros(count);
    const double bn=finite(rhs.Norml2(),"linear right hand side");
    if(bn>0.) {
        mfem::GSSmoother pre(reduced);
        SparseProduct sparseProduct(reduced);
        mfem::CGSolver cg;
        mfem::GMRESSolver gmres;
        gmres.SetKDim(60);
        mfem::IterativeSolver& solver=nonsym ? static_cast<mfem::IterativeSolver&>(gmres) : cg;
        solver.SetPrintLevel(-1);
        solver.SetRelTol(std::min(1.e-11,tol*.01)); solver.SetAbsTol(0.);
        solver.SetMaxIter(4000); solver.SetOperator(sparseProduct); solver.SetPreconditioner(pre);
        solver.Mult(rhs,y);
        iterations+=solver.GetNumIterations();
        auto residual=zeros(count); reduced.Mult(y,residual); residual-=rhs;
        require(solver.GetConverged() && finite(residual.Norml2()/bn,"linear residual")<=tol,
                "Linear equilibrium failed residual tolerance");
    }
    for(int i=0;i<x.Size();++i) if(rows[i]>=0) x[i]=finite(scaling[rows[i]]*y[rows[i]],"linear solution");
    return x;
}
void saveTable(const fs::path& path,const std::string& header,const std::vector<std::vector<double>>& rows) {
    std::ofstream out(path); out.exceptions(std::ios::failbit|std::ios::badbit);
    out<<header<<'\n'<<std::setprecision(17);
    for(const auto& row:rows) {
        for(size_t i=0;i<row.size();++i) out<<(i?",":"")<<finite(row[i],"table value");
        out<<'\n';
    }
    out.close();
}
std::string receipt(const std::string& mode,const Report& values) {
    std::ostringstream out;
    out<<std::setprecision(17)<<"{\"solver\":\""<<mode<<"\",\"units\":\"SI\",\"converged\":true";
    for(const auto& [k,v]:values) out<<",\""<<k<<"\":"<<finite(v,"receipt");
    return out.str()+"}";
}
}

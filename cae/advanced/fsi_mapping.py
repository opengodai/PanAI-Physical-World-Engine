"""Consistent displacement interpolation and its work-conjugate load transpose."""
import csv
import math

from panai_fsi_foam import ZERO, add, cross, dot, require, scale


def surface(files, boundary_id):
    with (files/"nodes.csv").open() as stream:
        nodes={int(r["node"]):tuple(float(r[key]) for key in ("x_m","y_m","z_m"))
               for r in csv.DictReader(stream)}
    with (files/"faces.csv").open() as stream:
        tri=[tuple(int(r[key]) for key in ("node0","node1","node2","node3") if int(r[key])>=0) for r in csv.DictReader(stream)
             if int(r["boundary"])==boundary_id]
    require(tri,"Empty solid interface")
    return nodes,tri


class Tree:
    def __init__(self, ids, bounds):
        lo=tuple(min(bounds[i][0][j] for i in ids) for j in range(3))
        hi=tuple(max(bounds[i][1][j] for i in ids) for j in range(3))
        self.bounds=(lo,hi)
        self.ids=ids
        self.children=()
        if len(ids)>16:
            j=max(range(3),key=lambda k:hi[k]-lo[k])
            ids=sorted(ids,key=lambda i: bounds[i][0][j]+bounds[i][1][j])
            mid=len(ids)//2
            self.children=(Tree(ids[:mid],bounds),Tree(ids[mid:],bounds))
            self.ids=()

    def candidates(self, point, tol):
        lo,hi=self.bounds
        if all(lo[i]-tol<=point[i]<=hi[i]+tol for i in range(3)):
            yield from self.ids
            for child in self.children:
                yield from child.candidates(point,tol)


def face_shape(x, vertices):
    if len(vertices)==3:
        a,b,c=vertices
        ab=add(b,a,-1); ac=add(c,a,-1); ax=add(x,a,-1)
        aa=dot(ab,ab); bb=dot(ac,ac); abac=dot(ab,ac); den=aa*bb-abac*abac
        require(den>0,"Degenerate triangular interface")
        u=(bb*dot(ax,ab)-abac*dot(ax,ac))/den
        v=(aa*dot(ax,ac)-abac*dot(ax,ab))/den
        return (1-u-v,u,v)
    a,b,c,d=vertices
    ab=add(b,a,-1); ad=add(d,a,-1); twist=add(add(c,b,-1),ad,-1)
    u=v=.5
    for _ in range(24):
        residual=add(x,add(add(add(a,ab,u),ad,v),twist,u*v),-1)
        gu=add(ab,twist,v); gv=add(ad,twist,u)
        aa=dot(gu,gu); bb=dot(gv,gv); abgv=dot(gu,gv); den=aa*bb-abgv*abgv
        if den<=0:
            return ()
        du=(bb*dot(residual,gu)-abgv*dot(residual,gv))/den
        dv=(aa*dot(residual,gv)-abgv*dot(residual,gu))/den
        u+=du; v+=dv
        if max(abs(du),abs(dv))<1e-12:
            return ((1-u)*(1-v),u*(1-v),u*v,(1-u)*v)
    return ()


def make_map(points, nodes, triangles, tolerance):
    bounds=[(tuple(min(nodes[n][j] for n in tri) for j in range(3)),
             tuple(max(nodes[n][j] for n in tri) for j in range(3))) for tri in triangles]
    tree=Tree(list(range(len(triangles))),bounds)
    mapping={}
    for idx,x in points.items():
        best=None
        for i in tree.candidates(x,tolerance):
            tri=triangles[i]; vertices=[nodes[n] for n in tri]
            w=face_shape(x,vertices)
            if not w or min(w)<-1e-9:
                continue
            distance=math.dist(x,tuple(sum(weight*pt[j] for weight,pt in zip(w,vertices,strict=True)) for j in range(3)))
            if distance<=tolerance and (best is None or distance<best[0]):
                best=(distance,list(zip(tri,w)))
        require(best is not None,f"Fluid point {idx} has no solid facet within mapping tolerance")
        mapping[idx]=best[1]
    return mapping


def interpolate(mapping, field):
    return {i:tuple(sum(w*field[n][k] for n,w in shape) for k in range(3))
            for i,shape in mapping.items()}


def polygon(face, xyz):
    pts=[xyz[i] for i in face]; count=len(pts)
    centre=tuple(sum(p[j] for p in pts)/count for j in range(3))
    wedges=[scale(cross(add(pts[i],centre,-1),add(pts[(i+1)%count],centre,-1)),.5) for i in range(count)]
    sf=tuple(sum(v[k] for v in wedges) for k in range(3))
    size=math.sqrt(dot(sf,sf))
    require(size>0,"Degenerate moving interface")
    fractions=[dot(sf,w)/size**2 for w in wedges]
    require(min(fractions)>0,"Nonconvex or folded fluid interface polygon")
    weights=[(1/count+fractions[i-1]+fractions[i])/3 for i in range(count)]
    return sf,size,weights


def forces(faces, xyz, pressure, shear, density, mapping, increments):
    solid={}; total=ZERO; fluid_work=0.; areas=0.; normal=0.; reference_force=0.
    delta=interpolate(mapping,increments)
    for face,p,tau in zip(faces,pressure,shear,strict=True):
        sf,area,weights=polygon(face,xyz)
        # Foundation 13 wallShearStress is -devSigma on the fluid patch.
        force=add(scale(sf,density*p),tau,-density*area)
        total=add(total,force); areas+=area; normal+=density*p*area
        reference_force+=math.sqrt(dot(force,force))
        for i,w in zip(face,weights,strict=True):
            fluid_work+=w*dot(force,delta[i])
            for n,v in mapping[i]:
                solid[n]=add(solid.get(n,ZERO),force,w*v)
    work=sum(dot(f,increments[n]) for n,f in solid.items())
    resultant=tuple(sum(f[k] for f in solid.values()) for k in range(3))
    force_error=math.dist(resultant,total)
    work_error=abs(work-fluid_work)
    require(force_error<=1e-11*max(reference_force,1e-14),"Interface resultant is not conserved")
    require(work_error<=1e-11*max(reference_force*max((math.dist(ZERO,x) for x in delta.values()),default=0.),1e-18),
            "Interface virtual work is not conserved")
    return solid,dict(areaM2=areas,meanPressurePa=normal/areas,forceErrorN=force_error,
                      workErrorJ=work_error,interfaceWorkJ=work,forceN=resultant)

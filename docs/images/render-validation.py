"""Plot README figures from accepted solver outputs and CTest's JUnit report."""
import argparse
import json
from pathlib import Path
import xml.etree.ElementTree as ET

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.patches import Rectangle

INK, BLUE, TEAL, GRAY = "#14283d", "#155fbb", "#087d72", "#526578"
BG, RULE = "#f3f6fa", "#d6e0eb"
plt.rcParams.update({"font.family":"DejaVu Sans", "text.color":INK, "axes.labelcolor":INK,
                     "axes.spines.top":False, "axes.spines.right":False, "axes.edgecolor":"#8293a5",
                     "axes.titleweight":"bold", "xtick.color":GRAY, "ytick.color":GRAY, "font.size":10.5})


def figure(index, title, subtitle):
    fig = plt.figure(figsize=(11, 4.8), facecolor=BG)
    fig.text(.062, .924, index, color=BLUE, size=10, weight="bold")
    fig.text(.062, .828, title, size=21, weight="bold")
    fig.text(.063, .764, subtitle, size=10.5, color=GRAY)
    fig.add_artist(plt.Line2D([.063, .94], [.717,.717], transform=fig.transFigure, color=RULE))
    return fig


def save(fig, out, name, source):
    fig.text(.063, .035, source, color=GRAY, size=9)
    fig.savefig(out/name, dpi=160, facecolor=BG)
    plt.close(fig)


def tension(root, out):
    mesh = (root/"model.mesh").read_text().split("vertices\n", 1)[1].splitlines()
    xyz = 1000*np.loadtxt(mesh[2:2+int(mesh[0])])
    field = 1000*np.loadtxt((root/"displacement.gf").read_text().split("\n\n",1)[1].splitlines())
    history = np.genfromtxt(root/"iterations.csv", delimiter=",", names=True)
    assert len(xyz)==len(field)==8 and np.isclose(field[:,0].max(),25)
    fig=figure("01 / FINITE DEFORMATION", "Axial extension of a Neo-Hookean bar",
               "100 mm reference length · nominal axial traction 450 MPa at full load")
    ax=fig.add_axes([.087,.26,.48,.35])
    old, expanded = xyz[:,0], xyz[:,0]+field[:,0]
    ax.add_patch(Rectangle((old.min(),-.9),np.ptp(old),.35,fill=False,linestyle="--",edgecolor=GRAY))
    im=ax.imshow(np.linspace(field[:,0].min(),field[:,0].max(),256)[None,:],
                 extent=(expanded.min(),expanded.max(),-.42,-.07), cmap="viridis", aspect="auto")
    ax.scatter(np.unique(expanded),[-.245]*2,s=32,fc="white",ec=INK,zorder=5)
    ax.set(xlim=(-4,135),ylim=(-1.05,.18),yticks=[-.725,-.245],yticklabels=["Reference","Deformed"],xlabel="Axial coordinate x [mm]")
    ax.set_title("Axial section and nodal displacement",loc="left",pad=8)
    cb=fig.colorbar(im,cax=fig.add_axes([.14,.105,.32,.022]),orientation="horizontal")
    cb.set_ticks([0,12.5,25]); cb.ax.tick_params(labelsize=9)
    fig.text(.472,.108,"uₓ [mm]",size=9,color=GRAY)
    ax=fig.add_axes([.685,.26,.247,.36])
    ax.plot(history["factor"],history["strain_energy_J"],"o-",color=BLUE,lw=2.2)
    ax.set(xlabel="Load factor [–]",ylabel="Strain energy [J]",ylim=(0,650))
    ax.set_title("Energy by load step",loc="left",pad=8); ax.grid(alpha=.24)
    save(fig,out,"v030-nonlinear-benchmark.png",
         "MFEM result fields and iterations.csv  |  End displacement 25.000 mm  |  Max. relative residual 9.36e-12")


def fsi(root, out):
    read=lambda case: json.loads((root/case/"coupling.json").read_text())[0]
    coarse,fine=read("first"),read("refined")
    # Independent 1D reference from cae/advanced/check_fsi.py.
    dt=.01; u=100/(1000+(4*100/3+50)/dt**2); p=100-50*u/dt**2
    fig=figure("02 / TWO-WAY COUPLING","Fluid–structure mesh refinement",
               "OpenFOAM ALE + MFEM Newmark · pressure-driven fluid column · first accepted step at 10 ms")
    for left, title, unit, vals in [
        (.10,"Interface displacement","µm",[1e6*coarse["displacementM"],1e6*fine["displacementM"],1e6*u]),
        (.555,"Mean wall pressure","Pa",[coarse["meanPressurePa"],fine["meanPressurePa"],p])]:
        ax=fig.add_axes([left,.23,.36,.35]); labels=["4 cells","16 cells","1D reference"]
        bars=ax.bar(labels,vals,color=[BLUE,TEAL,"#a0aec0"],width=.55)
        ax.bar_label(bars,labels=[f"{n:.3f}" for n in vals],padding=5,fontsize=10)
        ax.set(ylim=(0,max(vals)*1.23),ylabel=unit); ax.set_title(title,loc="left",pad=9)
        ax.grid(axis="y",alpha=.24); ax.set_axisbelow(True)
    save(fig,out,"v030-fsi-refinement.png",
         f"Axial fluid cell counts  |  Refined case: {fine['iterations']} coupling iterations  |  Force transfer error {fine['forceErrorN']:.2e} N")


def casting(root, out):
    test=ET.parse(root).getroot().find("testcase[@name='panai-casting-discrete-optimum']")
    assert test.find("failure") is None
    data=json.loads(test.findtext("system-out"))
    fig=figure("03 / DISCRETE DESIGN SEARCH","Y-runner design evaluation",
               "Both candidates evaluated with OCCT, Gmsh, OpenFOAM filling and MFEM cooling")
    for left,title,units,key,scale in [(.10,"Additional feed volume","mm³","feedVolumeMm3",1),
                                      (.56,"Filled volume at end time","%","unfilledFraction",100)]:
        ax=fig.add_axes([left,.23,.35,.35])
        vals=[data[n][key] for n in ("winner","second")]
        vals=[100-v*scale for v in vals] if scale==100 else vals
        bars=ax.bar(["Ø 2.5 mm","Ø 3.5 mm"],vals,width=.55,color=[TEAL,BLUE])
        ax.bar_label(bars,labels=[f"{v:.3f}" for v in vals],padding=5)
        ax.set(ylim=(0,max(vals)*1.25),ylabel=units); ax.set_title(title,loc="left",pad=9)
        ax.grid(axis="y",alpha=.24); ax.set_axisbelow(True)
    save(fig,out,"v030-casting-optimization.png",
         "v0.3.0 qualification  |  Branch diameter varied  |  Short filling benchmark  |  Minimum feed-volume candidate: Ø 2.5 mm")


def offline(path,out):
    data=json.loads(path.read_text())
    assert data["networkBlocked"] and data["verifiedSampleCount"]==21 and data["dispatchedSubcommands"]==26
    fig=figure("RELEASE QUALIFICATION / v0.2.2","Offline Linux runtime validation",
               "Relocated release archive · Linux x86-64 · network blocked during sample execution")
    for left, value,label,note in [
        (.08,"26","CLI subcommands","Executable inventory after extraction"),
        (.39,"21 / 21","Offline samples","Successful acceptance runs"),
        (.70,"2","SDKs","C++ and browser build / usage checks")]:
        fig.text(left,.51,value,size=35,weight="bold",color=BLUE)
        fig.text(left,.365,label,size=13,weight="bold")
        fig.text(left,.275,note,size=9,color=GRAY)
    save(fig,out,"platform-offline-validation.png","Source: v0.2.2 qualification.json  |  Historical offline package evidence")


def geometry(source, out, is_board):
    from scipy.spatial import ConvexHull
    if is_board:
        import cadquery as cq
        shape=cq.importers.importStep(str(source)).val()
        assert len(shape.Solids())==1 and np.isclose(shape.Volume(),304)
        vertices=np.array([v.toTuple() for v in shape.tessellate(.02)[0]])
        views=[((0,1),"Plan"),((0,2),"Edge elevation")]
        title,subtitle="KiCad board substrate · STEP readback","Exact CAD reimport: one solid · 304 mm³"
        name="kicad-step-readback.png"
    else:
        import ifcopenshell
        import ifcopenshell.geom
        model=ifcopenshell.open(str(source))
        column,=model.by_type("IfcColumn")
        shape=ifcopenshell.geom.create_shape(ifcopenshell.geom.settings(),column)
        vertices=1000*np.asarray(shape.geometry.verts).reshape(-1,3)
        assert np.allclose(np.sort(np.ptp(vertices,axis=0)),[200,300,3000])
        views=[((0,2),"Elevation"),((0,1),"Cross-section")]
        title,subtitle="Native IFC column · dimensional readback","C++ SDK export · IfcColumn · 200 × 300 × 3,000 mm"
        name="cpp-sdk-ifc-column.png"
    vertices -= vertices.min(axis=0)
    fig=figure("MODEL READBACK / HISTORICAL QUALIFICATION",title,subtitle)
    for left,(axes,title) in zip((.08,.53),views,strict=True):
        pts=np.unique(vertices[:,axes],axis=0)
        poly=pts[ConvexHull(pts).vertices]
        width,height=np.ptp(pts,axis=0)
        ax=fig.add_axes([left,.19,.39,.44])
        ax.set_title(title,weight="bold",loc="left")
        ax.fill(*poly.T,fc="#cfe2f6",ec=BLUE,lw=1.5)
        ax.set(xlim=(-.32*width,1.42*width),ylim=(-.35*height,1.15*height))
        ax.set_aspect("equal", adjustable="box")
        label=lambda value:f"{value:g} mm"
        ax.annotate("",(0,-height*.115),(width,-height*.115),arrowprops={"arrowstyle":"<->","color":GRAY})
        ax.text(width/2,-height*.14,label(width),ha="center",va="top",color=GRAY)
        ax.annotate("",(width*1.18,0),(width*1.18,height),arrowprops={"arrowstyle":"<->","color":GRAY})
        ax.text(width*1.22,height/2,label(height),ha="left",va="center",color=GRAY)
        ax.axis("off")
    save(fig,out,name,"Orthographic outlines and dimensions extracted from the accepted model")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tension",type=Path,required=True)
    parser.add_argument("--fsi",type=Path,required=True)
    parser.add_argument("--junit",type=Path,required=True)
    parser.add_argument("--offline",type=Path,required=True)
    parser.add_argument("--board",type=Path)
    parser.add_argument("--column",type=Path)
    parser.add_argument("--output",type=Path,default=Path(__file__).resolve().parent)
    args=parser.parse_args()
    tension(args.tension,args.output)
    fsi(args.fsi,args.output)
    casting(args.junit,args.output)
    offline(args.offline,args.output)
    if args.board:
        geometry(args.board,args.output,True)
    if args.column:
        geometry(args.column,args.output,False)

"""Render the STEP housing and three native MFEM cooling snapshots."""

import argparse
import csv
from pathlib import Path

import cadquery as cq
import numpy as np
import vtk
from PIL import Image, ImageDraw, ImageFont
from vtk.util.numpy_support import numpy_to_vtk, numpy_to_vtkIdTypeArray, vtk_to_numpy

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("step", type=Path)
parser.add_argument(
    "cooling", type=Path, help="Parent of the three cool-<seconds>s output directories"
)
parser.add_argument("frames", type=Path, help="New output directory")
args = parser.parse_args()
mesh = (args.cooling / "cool-3s/model.mesh").read_text().splitlines()
start = mesh.index("vertices")
count = int(mesh[start + 1])
xyz = (
    np.array([line.split() for line in mesh[start + 3 : start + 3 + count]], float)
    * 1000
)
start = mesh.index("boundary")
faces = np.array(
    [line.split() for line in mesh[start + 2 : start + 2 + int(mesh[start + 1])]], int
)[:, 2:]
model = cq.importers.importStep(str(args.step)).val()
cad_xyz, cad_faces = model.tessellate(1.3)


def poly(points, triangles):
    data = vtk.vtkPolyData()
    coordinates = vtk.vtkPoints()
    coordinates.SetData(numpy_to_vtk(np.asarray(points), deep=True))
    data.SetPoints(coordinates)
    cells = vtk.vtkCellArray()
    cells.SetData(
        numpy_to_vtkIdTypeArray(np.arange(0, 3 * len(triangles) + 1, 3), deep=True),
        numpy_to_vtkIdTypeArray(
            np.asarray(triangles, dtype=np.int64).ravel(), deep=True
        ),
    )
    data.SetPolys(cells)
    return data


cad = poly([point.toTuple() for point in cad_xyz], cad_faces)
fem = poly(xyz, faces)
gradient = vtk.vtkColorTransferFunction()
anchors = [
    (950, (0.10, 0.40, 0.69)),
    (1120, (0.07, 0.69, 0.69)),
    (1310, (0.95, 0.76, 0.25)),
    (1520, (0.99, 0.30, 0.09)),
]
for kelvin, color in anchors:
    gradient.AddRGBPoint(kelvin, *color)


def view(data, phase, thermal):
    normal = vtk.vtkPolyDataNormals()
    normal.SetInputData(data)
    normal.SetFeatureAngle(45)
    normal.ConsistencyOn()
    mapper = vtk.vtkPolyDataMapper()
    mapper.SetInputConnection(normal.GetOutputPort())
    mapper.SetScalarVisibility(thermal)
    if thermal:
        mapper.SetLookupTable(gradient)
        mapper.SetScalarRange(950, 1520)
    actor = vtk.vtkActor()
    actor.SetMapper(mapper)
    actor.GetProperty().SetColor(0.55, 0.68, 0.71)
    actor.GetProperty().SetAmbient(0.55 if thermal else 0.24)
    actor.GetProperty().SetDiffuse(0.62 if thermal else 0.78)
    actor.GetProperty().SetSpecular(0.10 if thermal else 0.47)
    actor.GetProperty().SetSpecularPower(27)
    renderer = vtk.vtkRenderer()
    renderer.SetBackground(0.063, 0.114, 0.157)
    renderer.AddActor(actor)
    camera = renderer.GetActiveCamera()
    camera.SetPosition(650 + phase * 55, -930, 640)
    camera.SetFocalPoint(0, 0, 138)
    camera.SetViewUp(0, 0, 1)
    camera.ParallelProjectionOn()
    camera.SetParallelScale(307)
    renderer.ResetCameraClippingRange()
    window = vtk.vtkEGLRenderWindow()
    window.SetOffScreenRendering(1)
    window.SetSize(484, 365)
    window.SetMultiSamples(8)
    window.AddRenderer(renderer)
    window.Render()
    grab = vtk.vtkWindowToImageFilter()
    grab.SetInput(window)
    grab.Update()
    rgb = vtk_to_numpy(grab.GetOutput().GetPointData().GetScalars()).reshape(
        365, 484, 3
    )
    image = Image.fromarray(rgb[::-1].copy())
    window.Finalize()
    return image


args.frames.mkdir()
for index, second in enumerate((3, 15, 35)):
    directory = args.cooling / f"cool-{second}s"
    if (directory / "model.mesh").read_text().splitlines() != mesh:
        raise ValueError(f"Cooling mesh differs from the reference at {second} s")
    field = np.loadtxt(directory / "temperature.gf", skiprows=5)
    assert field.shape == (len(xyz),)
    fem.GetPointData().SetScalars(numpy_to_vtk(field, deep=True))
    with (directory / "cooling.csv").open() as stream:
        row = list(csv.DictReader(stream))[-1]
    image = Image.new("RGB", (1024, 576), "#101d28")
    draw = ImageDraw.Draw(image)

    def text(x, y, label, size, bold=False, color="#eef8ff", *, canvas=draw):
        path = "DejaVuSans" + ("-Bold" if bold else "") + ".ttf"
        canvas.text((x, y), label, fill=color, font=ImageFont.truetype(path, size))

    text(38, 26, "PanAI  /  HEAVY GEARBOX HOUSING", 33, True)
    text(
        40,
        73,
        "Manufacturing engineering  ·  post-fill casting and mold cooling",
        17,
        color="#a9c0d1",
    )
    image.paste(view(cad, index - 1, False), (23, 105))
    image.paste(view(fem, index - 1, True), (517, 105))
    text(44, 470, "EXACT CAD  /  CASTING CAVITY", 16, True)
    text(534, 470, f"MFEM SURFACE  /  {second:02d} s", 16, True)
    text(44, 508, "One solid  ·  65,191 tetrahedra", 16, color="#a9c0d1")
    text(534, 498, f"Volume mean {float(row['mean_K']):.1f} K", 17)
    for offset in range(420):
        rgb = tuple(round(c * 255) for c in gradient.GetColor(950 + 570 * offset / 419))
        draw.line((535 + offset, 530, 535 + offset, 540), fill=rgb)
    text(535, 548, "950 K", 12, color="#b1c8d4")
    text(910, 548, "1520 K", 12, color="#b1c8d4")
    image.save(args.frames / f"gearbox-{index}.png")

frames = [Image.open(args.frames / f"gearbox-{index}.png") for index in range(3)]
frames[0].save(
    args.frames / "gearbox.gif",
    save_all=True,
    append_images=frames[1:],
    duration=[1000, 1000, 1700],
    loop=0,
    optimize=True,
)

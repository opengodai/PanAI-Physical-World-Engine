"""Render the staged drive-station assembly directly from its named STEP components."""

import argparse
import json
from pathlib import Path

import cadquery as cq
import numpy as np
import vtk
from PIL import Image, ImageDraw, ImageFont
from vtk.util.numpy_support import numpy_to_vtk, numpy_to_vtkIdTypeArray, vtk_to_numpy


def actor(shape, hue):
    vertices, triangles = shape.tessellate(2.0)
    points = vtk.vtkPoints()
    points.SetData(numpy_to_vtk(np.array([v.toTuple() for v in vertices]), deep=True))
    cells = vtk.vtkCellArray()
    cells.SetData(
        numpy_to_vtkIdTypeArray(
            np.arange(0, 3 * len(triangles) + 1, 3, dtype=np.int64), deep=True
        ),
        numpy_to_vtkIdTypeArray(
            np.asarray(triangles, dtype=np.int64).ravel(), deep=True
        ),
    )
    polyhedron = vtk.vtkPolyData()
    polyhedron.SetPoints(points)
    polyhedron.SetPolys(cells)
    normals = vtk.vtkPolyDataNormals()
    normals.SetInputData(polyhedron)
    normals.SetFeatureAngle(40)
    mapper = vtk.vtkPolyDataMapper()
    mapper.SetInputConnection(normals.GetOutputPort())
    result = vtk.vtkActor()
    result.SetMapper(mapper)
    result.GetProperty().SetColor(*hue)
    result.GetProperty().SetAmbient(0.48)
    result.GetProperty().SetDiffuse(0.76)
    result.GetProperty().SetSpecular(0.33)
    result.GetProperty().SetSpecularPower(27)
    return result


def render(directory, output):
    if output.exists():
        raise FileExistsError(output)
    report = json.loads((directory / "assembly.json").read_text())
    assembly = cq.Assembly.importStep(str(directory / "conveyor-drive.step"))
    renderer = vtk.vtkRenderer()
    renderer.SetBackground(0.045, 0.083, 0.117)
    renderer.SetBackground2(0.115, 0.174, 0.219)
    renderer.GradientBackgroundOn()
    stage_actors = []
    for stage in report["stages"]:
        actors = []
        for component in stage["components"]:
            item = assembly.objects[component["name"]]
            if len(item.obj.Solids()) != 1:
                raise ValueError(
                    f"STEP component is not one solid: {component['name']}"
                )
            shape = item.obj.moved(item.loc)
            actors.append(actor(shape, item.color.toTuple()[:3]))
        stage_actors.append(actors)
        for item in actors:
            renderer.AddActor(item)

    floor = vtk.vtkPlaneSource()
    floor.SetOrigin(-14000, -14000, -3)
    floor.SetPoint1(17000, -14000, -3)
    floor.SetPoint2(-14000, 14000, -3)
    floor_mapper = vtk.vtkPolyDataMapper()
    floor_mapper.SetInputConnection(floor.GetOutputPort())
    floor_actor = vtk.vtkActor()
    floor_actor.SetMapper(floor_mapper)
    floor_actor.GetProperty().SetColor(0.23, 0.32, 0.38)
    renderer.AddActor(floor_actor)

    camera = renderer.GetActiveCamera()
    camera.ParallelProjectionOn()
    camera.SetParallelScale(1400)
    camera.SetFocalPoint(1200, -720, 460)
    camera.SetViewUp(0, 0, 1)
    window = vtk.vtkEGLRenderWindow()
    window.SetOffScreenRendering(1)
    window.SetMultiSamples(4)
    window.SetSize(1120, 448)
    window.AddRenderer(renderer)

    labels = (
        ("Welded bed", "Bed crossmembers, mounting feet and bearing risers"),
        ("Head and return stations", "Drums, shaft bearings and carry / return idlers"),
        (
            "Drive train integration",
            "Finned motor, couplings and cast reduction gearbox",
        ),
        ("Continuous belt", "Full-width belt wraps the head and return drums"),
        ("Drive station assembly", "Complete CAD arrangement with guards and railings"),
    )
    frames = []
    # Begin with the complete station, then replay fitting operations.
    for frame, stage in enumerate((4, 4, 0, 0, 1, 1, 2, 2, 3, 3, 4, 4, 4, 4)):
        for index, actors in enumerate(stage_actors):
            for item in actors:
                item.SetVisibility(index <= stage)
        camera.SetPosition(4920 + 65 * frame, -6620 + 100 * frame, 4570)
        renderer.ResetCameraClippingRange()
        window.Render()
        capture = vtk.vtkWindowToImageFilter()
        capture.SetInput(window)
        capture.Update()
        pixels = vtk_to_numpy(capture.GetOutput().GetPointData().GetScalars())

        image = Image.new("RGB", (1120, 644), "#101d29")
        image.paste(Image.fromarray(pixels.reshape(448, 1120, 3)[::-1].copy()), (0, 94))
        draw = ImageDraw.Draw(image)
        draw.text(
            (37, 23),
            "PanAI  /  MINING CONVEYOR DRIVE STATION",
            "#eef8ff",
            ImageFont.truetype("DejaVuSans-Bold.ttf", 33),
        )
        draw.text(
            (39, 67),
            "Heavy equipment engineering  ·  CAD assembly sequence",
            "#afc7d6",
            ImageFont.truetype("DejaVuSans.ttf", 18),
        )
        draw.text(
            (39, 552),
            labels[stage][0],
            "#eff8fc",
            ImageFont.truetype("DejaVuSans-Bold.ttf", 22),
        )
        draw.text(
            (39, 590),
            labels[stage][1],
            "#b0cbd9",
            ImageFont.truetype("DejaVuSans.ttf", 17),
        )
        current_count = sum(len(items) for items in stage_actors[: stage + 1])
        draw.text(
            (1082, 553),
            f"{current_count} / {report['components']} components",
            "#f3c874",
            ImageFont.truetype("DejaVuSans-Bold.ttf", 19),
            anchor="ra",
        )
        draw.text(
            (1082, 591),
            "760 mm belt · 2,600 mm drum centres",
            "#b0cbd9",
            ImageFont.truetype("DejaVuSans.ttf", 16),
            anchor="ra",
        )
        frames.append(image)
    window.Finalize()
    frames[0].save(
        output,
        save_all=True,
        append_images=frames[1:],
        duration=290,
        loop=0,
        optimize=True,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("assembly", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    render(args.assembly, args.output)

import csv
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile


def run(*args, check=True):
    return subprocess.run(args, check=check, capture_output=True, text=True, timeout=12)


cad, inspect = sys.argv[1:]
with tempfile.TemporaryDirectory(dir=Path.cwd()) as directory:
    root = Path(directory)

    def stock(name, bounds, shape, heights, status="completed"):
        out = root / name
        out.mkdir()
        with (out / "stock-grid.csv").open("w", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow("schema,status,x_min_mm,x_max_mm,y_min_mm,y_max_mm,z_bottom_mm,z_top_mm,nx,ny".split(","))
            writer.writerow(["panai.mill-stock-grid.v1", status, *bounds, *shape])
        xmin, xmax, ymin, ymax, _, _ = bounds
        nx, ny = shape
        with (out / "stock-height.csv").open("w", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(("x_mm", "y_mm", "height_z_mm"))
            for iy in range(ny):
                for ix in range(nx):
                    writer.writerow((xmin + (ix + .5) * (xmax - xmin) / nx,
                                     ymin + (iy + .5) * (ymax - ymin) / ny, heights[iy * nx + ix]))
        return out

    def report(name, design, material, excess, missing, exit_code):
        output = root / name
        process = run(inspect, design, material, excess, missing, output, check=False)
        assert process.returncode == exit_code, (process.returncode, process.stdout, process.stderr)
        if exit_code == 65:
            assert not output.exists()
            return process.stderr
        with (output / "inspection-columns.csv").open(newline="") as stream:
            return json.loads((output / "result.json").read_text()), list(csv.DictReader(stream))

    design = root / "design.step"
    run(cad, "box", "2", "2", "2", design)
    bounds = (0, 2, 0, 2, 0, 3)
    shape = (2, 2)
    heights = (2.25, 1.5, 2, 2)
    material = stock("stock", bounds, shape, heights)
    result, columns = report("strict", design, material, ".2", ".4", 5)
    assert result["status"] == "out-of-tolerance" and result["failedColumns"] == 2
    assert result["excessFailedColumns"] == result["missingFailedColumns"] == 1
    assert math.isclose(result["exactDesignVolumeMm3"], 8) and result["sampledDesignVolumeMm3"] == 8
    assert result["sampledStockVolumeMm3"] == 7.75 and result["sampledOverlapVolumeMm3"] == 7.5
    assert result["excessVolumeMm3"] == .25 and result["missingVolumeMm3"] == .5
    assert [column["status"] for column in columns] == ["out-of-tolerance"] * 2 + ["within-tolerance"] * 2
    within, _ = report("loose", design, material, ".25", ".5", 0)
    assert within["status"] == "passed" and within["failedColumns"] == 0

    curved = root / "sphere.brep"
    run(cad, "sphere", "1", curved)
    sphere_stock = stock("sphere-stock", (-1, 1, -1, 1, -2, 2), (1, 1), (0,))
    sphere, rows = report("sphere", curved, sphere_stock, "0", "0", 5)
    assert math.isclose(sphere["exactDesignVolumeMm3"], 4 * math.pi / 3)
    assert sphere["sampledDesignVolumeMm3"] == sphere["sampledStockVolumeMm3"] == 8
    assert sphere["excessVolumeMm3"] == sphere["missingVolumeMm3"] == 4
    assert sphere["failedColumns"] == sphere["missingFailedColumns"] == sphere["excessFailedColumns"] == 1
    assert float(rows[0]["overlap_mm"]) == 1

    pocket_tool, layered = root / "pocket.brep", root / "layered.brep"
    run(cad, "box", "2", "2", ".25", pocket_tool)
    run(cad, "subtract", curved, pocket_tool, layered)
    layered_stock = stock("layered-stock", (-1, 1, -1, 1, -1, 1), (2, 2), (.75,) * 4)
    cavity, samples = report("layered-check", layered, layered_stock, "0", "0", 5)
    full = 2 * math.sqrt(.5)
    assert math.isclose(float(samples[-1]["nominal_material_mm"]), full - .25)
    assert math.isclose(cavity["sampledDesignVolumeMm3"], 4 * full - .25)
    assert math.isclose(cavity["excessVolumeMm3"], 7 - (4 * full - .25))
    assert cavity["missingVolumeMm3"] == 0

    interrupted = stock("interrupted", bounds, shape, heights, "initial-interference")
    assert "completed" in report("interrupted-report", design, interrupted, "0", "0", 65)
    assert "footprint" in report("no-footprint", curved, material, "0", "0", 65)
    with (material / "stock-height.csv").open("a") as stream:
        stream.write("1.5,1.5,2\n")
    assert "Extra stock grid rows" in report("malformed", design, material, ".25", ".5", 65)
    print(json.dumps({"strict": result, "sphere": sphere}))

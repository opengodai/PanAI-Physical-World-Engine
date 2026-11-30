"""Read a registered native GeoTIFF window for surface routing."""

import hashlib
import json
import math
import os
from pathlib import Path
import re
import runpy


helpers = runpy.run_path(str(Path(__file__).with_name("physical_ai_power_grid.py")))
record, scalar, unique_object, identifier = (helpers[key] for key in ("record", "scalar", "unique_object", "identifier"))


def bounded(path, maximum):
    if not path.is_file():
        raise ValueError("Expected a regular DEM or registry file")
    with path.open("rb") as stream:
        data = stream.read(maximum + 1)
    if len(data) > maximum:
        raise ValueError("DEM or registry exceeds the input byte limit")
    return data


def snapshot(dem_id):
    registry = Path(os.environ["PANAI_TERRAIN_DEM_REGISTRY"]).resolve(strict=True)
    catalog = json.loads(bounded(registry, 131072), object_pairs_hook=unique_object)
    if not isinstance(catalog, dict) or dem_id not in catalog:
        raise ValueError("Unknown registered DEM")
    spec = record(catalog[dem_id], ("file", "sha256", "verticalDatum", "verticalUnit"))
    if (not isinstance(spec["file"], str) or Path(spec["file"]).is_absolute() or
            spec["verticalUnit"] != "m"):
        raise ValueError("Registered DEM needs a relative file with metre elevations")
    datum = identifier(spec["verticalDatum"])
    path = (registry.parent / spec["file"]).resolve(strict=True)
    if registry.parent not in path.parents or path.suffix.lower() not in (".tif", ".tiff"):
        raise ValueError("DEM must be a GeoTIFF inside its registry directory")
    raw = bounded(path, 32 * 1024 * 1024)
    digest = hashlib.sha256(raw).hexdigest()
    if digest != spec["sha256"]:
        raise ValueError("Registered DEM SHA-256 changed")
    Path("terrain-source.tif").write_bytes(raw)
    return digest, datum


def run_job(_backend, _device, request):
    import numpy as np
    from osgeo import gdal, osr

    job = record(json.loads(request.read_bytes(), object_pairs_hook=unique_object),
                 ("schemaVersion", "terrainId", "demId", "window"))
    if type(job["schemaVersion"]) is not int or job["schemaVersion"] != 1:
        raise ValueError("Expected DEM schema version 1")
    terrain, dem = identifier(job["terrainId"]), identifier(job["demId"])
    window = record(job["window"], ("row", "column", "rows", "columns"))
    row, col, ny, nx = (window[key] for key in ("row", "column", "rows", "columns"))
    if any(type(value) is not int for value in (row, col, ny, nx)) or not (
            row >= 0 and col >= 0 and 2 <= ny <= 24 and 2 <= nx <= 24):
        raise ValueError("DEM windows require 2 to 24 rows and columns within the raster")
    digest, datum = snapshot(dem)
    gdal.UseExceptions()
    with gdal.OpenEx("terrain-source.tif", gdal.OF_RASTER | gdal.OF_READONLY, allowed_drivers=["GTiff"]) as data:
        transform = data.GetGeoTransform(can_return_null=True)
        crs = data.GetSpatialRef()
        if not transform or crs is None or not crs.IsProjected() or not math.isclose(crs.GetLinearUnits(), 1, abs_tol=1e-10):
            raise ValueError("DEM must be georeferenced in a metre-based projected CRS")
        origin_x, xstep, rx, origin_y, ry, ystep = transform
        if (not all(math.isfinite(value) for value in transform) or rx != 0 or ry != 0 or
                not .5 <= xstep <= 1000 or not math.isclose(xstep, -ystep, rel_tol=1e-10)):
            raise ValueError("Expected a north-up DEM with square pixels")
        if data.RasterCount != 1 or row + ny > data.RasterYSize or col + nx > data.RasterXSize:
            raise ValueError("DEM requires one elevation band and a complete window")
        code = crs.GetAuthorityCode(None)
        if crs.GetAuthorityName(None) != "EPSG" or not code or not re.fullmatch(r"[0-9]{3,6}", code):
            raise ValueError("DEM requires an identifiable projected EPSG CRS")
        band = data.GetRasterBand(1)
        if band.GetUnitType().lower() not in ("", "m", "metre", "meter"):
            raise ValueError("Native band elevation units conflict with the register")
        if math.prod(band.GetBlockSize()) > 16_777_216 or band.DataType not in (
                gdal.GDT_Byte, gdal.GDT_Int16, gdal.GDT_UInt16, gdal.GDT_Int32, gdal.GDT_UInt32,
                gdal.GDT_Float32, gdal.GDT_Float64):
            raise ValueError("DEM elevation storage or block size is unsupported")
        elevations = band.ReadAsArray(col, row, nx, ny).astype(np.float64)
        mask = band.GetMaskBand().ReadAsArray(col, row, nx, ny)
        if not np.all(mask) or not np.isfinite(elevations).all():
            raise ValueError("DEM window contains NoData or nonfinite elevations")
        scale, offset = band.GetScale(), band.GetOffset()
        if scale is not None:
            elevations *= scalar(scale, 1e-9, 1e6)
        if offset is not None:
            elevations += scalar(offset, -1e6, 1e6)
        if not ((elevations >= -1000) & (elevations <= 9000)).all():
            raise ValueError("DEM window elevations exceed the surface model range")
        target_crs = osr.SpatialReference()
        target_crs.ImportFromEPSG(4326)
        for srs in (crs, target_crs):
            srs.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
        to_wgs84 = osr.CoordinateTransformation(crs, target_crs)
        corners = [[to_wgs84.TransformPoint(origin_x + (col + x) * xstep, origin_y + (row + y) * ystep)[:2]
                    for x in range(nx + 1)] for y in range(ny + 1)]
        if any(not -180 <= lon <= 180 or not -90 <= lat <= 90 for line in corners for lon, lat in line):
            raise ValueError("DEM window failed the native WGS84 transformation")
    reference = {"crs": f"EPSG:{code}", "westM": origin_x + col * xstep, "northM": origin_y + row * ystep,
                 "verticalDatum": datum, "sourceSha256": digest}
    grid = {"schema": "panai.dem-grid.v1", "terrainId": terrain, "cellSizeM": xstep,
            "terrainM": elevations.tolist(), "spatialReference": reference, "geographicCorners": corners}
    Path("dem-grid.json").write_text(json.dumps(grid, allow_nan=False), encoding="utf-8")
    return {"terrainId": terrain, "rows": ny, "columns": nx, "gdalVersion": gdal.VersionInfo("RELEASE_NAME"),
            "spatialReference": reference, "files": [request.name, "terrain-source.tif", "dem-grid.json"]}

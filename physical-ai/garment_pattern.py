"""Convert a GarmentCode pattern into the garment worker's SI mesh and seam input."""

import math


def coords(raw, size, bound, np):
    if (not isinstance(raw, list) or len(raw) != size or
            any(type(value) not in (int, float) or not -bound <= value <= bound for value in raw)):
        raise ValueError(f"Expected {size} finite GarmentCode coordinates within {bound}")
    return np.asarray(raw, dtype=float)


def edge_samples(start, end, curvature, relative, units, np):
    t = np.linspace(0, 1, 257)[:, None]
    chord = end - start
    width = float(np.linalg.norm(chord))
    if width < 1e-6:
        raise ValueError("GarmentCode edge endpoints must be distinct")
    if curvature is None:
        return np.vstack((start, end))
    kind, params = ("quadratic", [curvature]) if isinstance(curvature, list) else (
        curvature.get("type"), curvature.get("params")) if isinstance(curvature, dict) else (None, None)
    degree = {"quadratic": 2, "cubic": 3}.get(kind) if isinstance(kind, str) else None
    if degree and isinstance(params, list) and len(params) == degree - 1:
        controls = [coords(point, 2, 1e7, np) for point in params]
        normal = np.array([-chord[1], chord[0]])
        controls = [start + u * chord + v * normal for u, v in controls] if relative else [
            point / units for point in controls]
        nodes = [start, *controls, end]
        return sum(math.comb(degree, k) * (1 - t) ** (degree - k) * t ** k * point
                   for k, point in enumerate(nodes))
    if kind != "circle" or not isinstance(params, list) or len(params) != 3:
        raise ValueError("Unsupported GarmentCode edge curvature")
    raw_radius, large, sweep = params
    if (type(raw_radius) not in (int, float) or not 0 < raw_radius <= 1000 * units or
            type(large) not in (int, bool) or large not in (0, 1) or
            type(sweep) not in (int, bool) or sweep not in (0, 1)):
        raise ValueError("Invalid GarmentCode circular arc radius or flags")
    # SVG's circular endpoint-to-center conversion in the pattern's XY plane.
    radius = max(width / 2, raw_radius / units)
    perpendicular = np.array([-chord[1], chord[0]]) / width
    height = math.sqrt(max(0., radius ** 2 - (width / 2) ** 2))
    center = (start + end) / 2 + (1 if large != sweep else -1) * height * perpendicular
    angle = math.atan2(*(start - center)[::-1])
    delta = 2 * math.asin(min(1., width / (2 * radius)))
    if large:
        delta = 2 * math.pi - delta
    angles = angle + (delta if sweep else -delta) * t[:, 0]
    samples = center + radius * np.column_stack((np.cos(angles), np.sin(angles)))
    samples[0], samples[-1] = start, end
    return samples


def pose(vertices, rotation, translation, units, np):
    cx, cy, cz = np.cos(np.deg2rad(rotation))
    sx, sy, sz = np.sin(np.deg2rad(rotation))
    rx = np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]])
    ry = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
    rz = np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]])
    in_pattern = np.column_stack((vertices, np.zeros(len(vertices)))) @ (rz @ ry @ rx).T + translation / units
    # GarmentCode is Y-up, the workbench is Z-up. Keep a right-handed frame.
    return in_pattern[:, [0, 2, 1]] * [1, -1, 1]


def read_panel(panel, units, relative, spacing, np):
    if not isinstance(panel, dict) or not {"vertices", "edges", "rotation", "translation"} <= panel.keys():
        raise ValueError("GarmentCode panels need vertices, edges and 3D placement")
    raw_vertices, raw_edges = panel["vertices"], panel["edges"]
    if (not isinstance(raw_vertices, list) or not 3 <= len(raw_vertices) <= 128 or
            not isinstance(raw_edges, list) or not 3 <= len(raw_edges) <= 128):
        raise ValueError("GarmentCode panels need bounded boundary vertices and edges")
    vertices = [coords(vertex, 2, 10 * units, np) / units for vertex in raw_vertices]
    rotation = coords(panel["rotation"], 3, 36000, np)
    translation = coords(panel["translation"], 3, 10 * units, np)
    edges, outgoing, targets = [], {}, set()
    for index, edge in enumerate(raw_edges):
        ends = edge.get("endpoints") if isinstance(edge, dict) else None
        if (not isinstance(ends, list) or len(ends) != 2 or
                any(type(v) is not int or not 0 <= v < len(vertices) for v in ends)):
            raise ValueError("GarmentCode edges need two existing endpoint IDs")
        a, b = ends
        if a in outgoing or b in targets:
            raise ValueError("GarmentCode panel edges must form a directed boundary loop")
        outgoing[a] = index
        targets.add(b)
        samples = edge_samples(vertices[a], vertices[b], edge.get("curvature"), relative, units, np)
        distances = np.r_[0., np.cumsum(np.linalg.norm(np.diff(samples, axis=0), axis=1))]
        count = max(2 if len(samples) > 2 else 1, math.ceil(distances[-1] / spacing - 1e-10))
        edges.append((a, b, samples, distances, count))
    order, vertex = [], edges[0][0]
    for _ in edges:
        index = outgoing.pop(vertex, None)
        if index is None:
            raise ValueError("GarmentCode panels require one closed boundary without holes")
        order.append(index)
        vertex = edges[index][1]
    if vertex != edges[0][0] or len(targets) != len(vertices):
        raise ValueError("GarmentCode panels require one closed boundary using every vertex")
    return edges, order, rotation, translation


def triangulate(panel, spacing, units, np, shapely):
    edges, order, rotation, translation = panel
    if sum(edge[-1] for edge in edges) > 384:
        raise ValueError("GarmentCode panel exceeds the mesh limit; increase meshSpacingM")
    outline, starts = [], {}
    for edge_id in order:
        a, _, samples, distances, count = edges[edge_id]
        stations = np.linspace(0., distances[-1], count, endpoint=False)
        starts[a] = len(outline)
        points = np.column_stack([np.interp(stations, distances, axis) for axis in samples.T])
        outline.extend(map(tuple, points))
    if len(outline) != len(set(outline)):
        raise ValueError("GarmentCode outline has coincident points; check meshSpacingM")
    polygon = shapely.Polygon(outline)
    if not polygon.is_valid or polygon.area < 1e-8:
        raise ValueError("GarmentCode outline is self-intersecting or has insufficient area")
    index = {point: i for i, point in enumerate(outline)}
    faces = []
    for triangle in shapely.constrained_delaunay_triangles(polygon).geoms:
        points = list(shapely.orient_polygons(triangle).exterior.coords)[:-1]
        faces.append([index[point] for point in points])
    # Split large faces internally without changing any of the seam or outer edge nodes.
    points = list(outline)
    refined = []
    while faces:
        face = faces.pop()
        a, b, c = (np.asarray(points[i]) for i in face)
        u, v = b - a, c - a
        area = abs(u[0] * v[1] - u[1] * v[0]) / 2
        if area > 1.5 * spacing ** 2:
            center = len(points)
            if center >= 384:
                raise ValueError("GarmentCode panel exceeds the mesh limit; increase meshSpacingM")
            points.append(tuple((a + b + c) / 3))
            faces.extend([[face[j], face[(j + 1) % 3], center] for j in range(3)])
        else:
            refined.append(face)
    chains = [list(range(starts[a], starts[a] + count)) + [starts[b]] for a, b, _, _, count in edges]
    return pose(np.asarray(points), rotation, translation, units, np).tolist(), refined, starts, chains


def convert(source, np, record, scalar, integer, identifier):
    try:
        import shapely
    except ImportError as error:
        raise ValueError("GarmentCode import requires Shapely 2.1+ with GEOS 3.10+ in the garment runtime") from error
    if not hasattr(shapely, "constrained_delaunay_triangles") or shapely.geos_version < (3, 10, 0):
        raise ValueError("GarmentCode import requires Shapely 2.1+ with GEOS 3.10+ in the garment runtime")
    record(source, ("specification", "meshSpacingM", "materials", "pinnedVertices", "maximumInitialGapM"))
    spacing = scalar(source["meshSpacingM"], .001, .25)
    maximum_gap = scalar(source["maximumInitialGapM"], 0, .5)
    spec = source["specification"]
    if not isinstance(spec, dict) or not {"pattern", "properties"} <= spec.keys():
        raise ValueError("Expected a GarmentCode specification with pattern and properties")
    pattern, properties = spec["pattern"], spec["properties"]
    if not isinstance(pattern, dict) or not isinstance(properties, dict):
        raise ValueError("Invalid GarmentCode pattern or properties")
    if properties.get("normalize_panel_translation", False):
        raise ValueError("Export GarmentCode panel placements with translation normalization already applied")
    units = scalar(properties.get("units_in_meter"), .1, 1e7)
    encoding = properties.get("curvature_coords", "relative")
    if encoding not in ("relative", "absolute"):
        raise ValueError("Unsupported GarmentCode curvature coordinates")
    raw_panels, stitches = pattern.get("panels"), pattern.get("stitches", [])
    if not isinstance(raw_panels, dict) or not 1 <= len(raw_panels) <= 8:
        raise ValueError("GarmentCode import supports 1 to 8 panels")
    if not isinstance(stitches, list) or len(stitches) > 24:
        raise ValueError("GarmentCode import supports up to 24 stitches")
    panels = {identifier(key): read_panel(value, units, encoding == "relative", spacing, np)
              for key, value in raw_panels.items()}
    materials, pins = source["materials"], source["pinnedVertices"]
    if not isinstance(materials, dict) or materials.keys() != panels.keys():
        raise ValueError("Provide a physical material for each GarmentCode panel")
    if not isinstance(pins, dict) or not pins.keys() <= panels.keys():
        raise ValueError("GarmentCode pin references must name existing panels")
    assignments, used = [], set()
    for stitch in stitches:
        if not isinstance(stitch, list) or not (len(stitch) == 2 or len(stitch) == 3 and stitch[2] == "right_wrong"):
            raise ValueError("Invalid GarmentCode stitch orientation")
        sides = []
        for side in stitch[:2]:
            record(side, ("panel", "edge"))
            name = identifier(side["panel"])
            if name not in panels:
                raise ValueError("GarmentCode stitch references an unknown panel")
            edge_id = integer(side["edge"], 0, len(panels[name][0]) - 1)
            ref = (name, edge_id)
            if ref in used:
                raise ValueError("GarmentCode edge appears in more than one stitch")
            used.add(ref)
            sides.append(ref)
        edges = [panels[name][0][i] for name, i in sides]
        count = max(edge[-1] for edge in edges)
        for (name, i), edge in zip(sides, edges, strict=True):
            panels[name][0][i] = (*edge[:-1], count)
        assignments.append((*sides, len(stitch) == 2))
    if sum(edge[-1] for panel in panels.values() for edge in panel[0]) > 576:
        raise ValueError("GarmentCode boundary exceeds the total mesh limit; increase meshSpacingM")
    generated, boundaries = [], {}
    for name, panel in panels.items():
        vertices, triangles, corners, boundaries[name] = triangulate(panel, spacing, units, np, shapely)
        raw_pins = pins.get(name, [])
        if not isinstance(raw_pins, list):
            raise ValueError("GarmentCode pins must list original corner vertex IDs")
        generated.append({"id": name, "verticesM": vertices, "triangles": triangles,
                          "pinnedVertexIds": [corners[integer(i, 0, len(corners) - 1)] for i in raw_pins],
                          "material": materials[name]})
    seams, references = [], {}
    for index, ((a, ia), (b, ib), reverse) in enumerate(assignments):
        chain_a, chain_b = boundaries[a][ia], boundaries[b][ib]
        name = f"stitch-{index}"
        seams.append({"id": name, "panelA": a, "panelB": b, "verticesA": chain_a[::-1] if reverse else chain_a,
                      "verticesB": chain_b, "maximumInitialGapM": maximum_gap})
        references[name] = {"panelA": a, "edgeA": ia, "panelB": b, "edgeB": ib, "reversedA": reverse}
    mapping = {"format": "GarmentCode", "unitsInMeter": units, "meshSpacingM": spacing,
               "panelBoundaryVertices": boundaries, "stitches": references}
    return generated, seams, mapping

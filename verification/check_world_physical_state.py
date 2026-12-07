"""World identity, SI units, geometry/material references and clock regression."""
import argparse
import copy
import json
from pathlib import Path
import sys
import tempfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("module_dir", type=Path)
    args = parser.parse_args()
    directory = args.module_dir.resolve()
    sys.path.insert(0,str(directory))
    from panai_world_store import validate_world, WorldStore, WorldConflict
    world = {"schemaVersion":1,"referenceFrame":{"type":"local-cartesian","origin":"building"},
             "assets":[{"id":"zone-buffer","kind":"thermal-buffer","label":"Building buffer",
                        "position":[0,0,0]}],"observations":[]}
    validate_world(world)  # Existing v1 documents remain accepted.
    world["physicalState"] = {
        "schemaVersion":1,"clock":{"originUtc":"2026-12-07T00:00:00Z","elapsedSeconds":0},
        "materials":[{"id":"buffer-material","label":"Water","densityKgM3":1000,
                      "specificHeatJkgK":4180,"thermalConductivityWmK":.6}],
        "geometry":[{"id":"buffer-geometry","kind":"box","dimensionsM":[1,1,1]}],
        "objects":[{"id":"zone-buffer","materialId":"buffer-material","geometryId":"buffer-geometry",
                    "state":[{"quantity":"temperature","unit":"K","value":300},
                             {"quantity":"energy","unit":"J","value":1000}]}]}
    validate_world(world)
    with tempfile.TemporaryDirectory(dir=directory) as tmp:
        project=Path(tmp)
        (project/"project.json").write_text("{}")
        store=WorldStore(project)
        first=store.update({"baseRevision":None,"world":world})
        assert store.read(first["revision"])["world"]==world
        next_world=copy.deepcopy(world)
        next_world["physicalState"]["clock"]["elapsedSeconds"]=60
        next_world["physicalState"]["objects"][0]["state"][1]["value"]=1100
        second=store.update({"baseRevision":first["revision"],"world":next_world})
        assert second["revision"]!=first["revision"]
        assert store.read()["world"]==next_world
        assert store.read(first["revision"])["world"]==world
        try:
            store.update({"baseRevision":first["revision"],"world":world})
        except WorldConflict:
            pass
        else:
            raise AssertionError("Stale world revision accepted")
    injections = [
        lambda x: x["clock"].update(elapsedSeconds=-1),
        lambda x: x["objects"][0].update(materialId="missing"),
        lambda x: x["objects"][0].update(geometryId="missing"),
        lambda x: x["objects"][0]["state"][0].update(unit="C"),
        lambda x: x["objects"][0]["state"][0].update(value=float("nan")),
        lambda x: x["objects"][0]["state"].append(copy.deepcopy(x["objects"][0]["state"][0])),
        lambda x: x["objects"][0].update(id="missing"),
        lambda x: x["geometry"][0].update(dimensionsM=[0,1,1]),
    ]
    for inject in injections:
        bad=copy.deepcopy(world)
        inject(bad["physicalState"])
        try:
            validate_world(bad)
        except ValueError:
            pass
        else:
            raise AssertionError("Invalid world physical state accepted")
    print(json.dumps({"worldRevisionRoundTrip":True,"legacyCompatible":True,
                      "staleRevisionRejected":True,"invalidStatesRejected":len(injections)}))


if __name__=="__main__":
    main()

"""Qualify two casting revisions, their inspection circuit, HDL decision and archived PDM baseline."""
import argparse
import csv
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from zipfile import ZipFile, ZIP_DEFLATED


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def qualify(root, args):
    source = Path(__file__).resolve().parents[1]
    env = dict(os.environ, PANAI_OPENFOAM_BIN=str(args.foam), GIT_AUTHOR_NAME="PanAI QA",
               GIT_COMMITTER_NAME="PanAI QA", GIT_AUTHOR_EMAIL="qa@example.invalid",
               GIT_COMMITTER_EMAIL="qa@example.invalid", PYTHONDONTWRITEBYTECODE="1")

    def run(*parts, expected=0):
        timeout = 1500 if parts[0] == "casting-study" and not args.short else 300
        proc = subprocess.run([args.engine, *map(str, parts)], cwd=root, env=env, text=True,
                              capture_output=True, timeout=timeout)
        if proc.returncode != expected:
            raise RuntimeError(f"{parts[0]} returned {proc.returncode}: {proc.stderr[-2200:]}")
        return proc.stdout

    def result(*parts):
        return json.loads(run(*parts).splitlines()[-1])

    def write(name, obj):
        (root / name).write_text(json.dumps(obj, indent=2)+"\n")

    def stored(name):
        return json.loads((root / name).read_bytes())

    def pdm(action, *params):
        return result("project", action, "archive", *params)

    def checkin(name, base, path, *components):
        saved = pdm("checkin", name, base, path, "qualification", *components)
        assert pdm("verify", name, base+1)["sha256"] == saved["sha256"] == sha(root/path)

    def bundle(target, files):
        with ZipFile(root/target, "x", ZIP_DEFLATED) as archive:
            for name,path in files.items():
                archive.write(path, name)
        with ZipFile(root/target) as archive:
            for name,path in files.items():
                assert hashlib.sha256(archive.read(name)).hexdigest() == sha(path)

    required = {"casting-study","casting-thermal","casting-feedback","project","eda","vcs","hdl"}
    assert required <= set(result("commands"))
    plan = json.loads((source/"casting/design-study.json").read_bytes())
    minimum_fill = .10 if args.short else .90
    if args.short:
        # Exercise the revised gate past the thermo instability previously observed at 0.131 s.
        plan["fill"]["durationS"] = 0.16
    (root/"test-curve.csv").write_text("niyama_sqrt_Ks_per_m,porosity_fraction\n0,0.01\n1e12,0.01\n")
    plan["cooling"].update(niyama={"evaluationK":315,"threshold":1},porosityCurve="test-curve.csv")
    write("plan-A.json", plan)
    run("cad", "box", 20, 10, 8, "coupon.step")
    first = result("casting-study", "plan-A.json", "lot-A")
    assert first["mode"] == "thermal-fill-state-transfer"
    assert first["filling"]["filledFraction"] >= minimum_fill and first["cooling"]["liquidFraction"] <= 1e-8
    assert math.isclose(first["processDesign"]["gateAreaMm2"], 16., rel_tol=1e-9)
    assert math.isclose(first["cooling"]["initialEnthalpyJ"], first["filling"]["state"]["enthalpyJ"], rel_tol=2e-7)
    assert first["cooling"]["metalVolumeM3"] < first["cooling"]["meshVolumeM3"]
    assert first["cooling"]["calibrationCoverageFraction"] > .95
    assert math.isclose(first["cooling"]["predictedPoreVolumeInRegionM3"],.01*first["cooling"]["calibratedRegionM3"])

    # A synthetic, labelled CT inspection exercises same-lot control. The papers
    # below remain separate external reference datasets with their own specimen IDs.
    (root/"mask.u8").write_bytes(bytes([2])*25 + bytes([1])*975 + bytes([0])*100)
    order_b = {**plan["workOrder"], "revision": "B", "lot": "test-002"}
    inspection = {"origin":"qualification-fixture", "source":"Known 3D voxel counts, rectangular coupon",
                  "workOrder":plan["workOrder"], "studySha256":sha(root/"lot-A/study.json"),
                  "maxSamplePorosityFraction":0.01,
                  "samples":[{"id":"coupon-ROI","mask":{"path":"mask.u8","shape":[11,10,10],"spacingMm":[0.1,0.1,0.2]}}],
                  "adjustment":{"workOrder":order_b,"processDesign":{"targetFillS":0.25}}}
    write("inspection-A.json", inspection)
    feedback = result("casting-feedback", "record", "lot-A", "inspection-A.json", "review-A")
    assert feedback["disposition"] == "hold-for-process-review" and feedback["samples"][0]["roiVoxels"] == 1000
    assert math.isclose(feedback["poreVolumeMm3"], 0.05) and math.isclose(feedback["weightedPorosityFraction"], 0.025)
    assert sha(root/"review-A/next-plan.json") == feedback["nextPlanSha256"]
    changed = stored("review-A/next-plan.json")
    assert changed["previousInspection"]["studySha256"] == inspection["studySha256"]
    second = result("casting-study","review-A/next-plan.json","lot-B")
    assert second["workOrder"] == order_b and math.isclose(second["processDesign"]["gateAreaMm2"], 12.8)
    assert second["filling"]["filledFraction"] >= minimum_fill and second["cooling"]["liquidFraction"] <= 1e-8
    run("casting-feedback","record","lot-B","inspection-A.json","wrong-lot",expected=65)
    assert not (root/"wrong-lot").exists()
    inspection_b = {**inspection, "workOrder":order_b, "studySha256":sha(root/"lot-B/study.json"),
                    "samples":[{"id":"coupon-ROI","inspectedVolumeMm3":2.,"poreVolumeMm3":0.01}]}
    del inspection_b["adjustment"]
    write("inspection-B.json", inspection_b)
    passed = result("casting-feedback","record","lot-B","inspection-B.json","review-B")
    assert passed["disposition"] == "within-inspection-limit" and math.isclose(passed["weightedPorosityFraction"],0.005)

    real = {}
    for name in ("alsi12-ct", "production-ct"):
        data = result("casting-feedback","reference",source/f"casting/reference/{name}.json",name)
        real[name] = [s["porosityFraction"] for s in data["samples"]]
        assert data["origin"] == "published-experiment" and "workOrder" not in data
    assert math.isclose(real["alsi12-ct"][0],0.00367) and math.isclose(real["alsi12-ct"][1],0.00153)
    assert len(real["production-ct"]) == 8 and stored("production-ct/feedback.json")["poreVolumeMm3"] is None
    for action, path, name in (("sch-erc","logic.kicad_sch","erc.json"),("pcb-drc","board.kicad_pcb","drc.json"),
                               ("sch-bom","logic.kicad_sch","bom.csv"),("sch-netlist","logic.kicad_sch","net.xml"),
                               ("pcb-step","board.kicad_pcb","board.step")):
        run("eda",action,source/"eda"/path,name)
    assert not stored("drc.json")["violations"] and not stored("drc.json")["unconnected_items"]
    assert all(not s["violations"] for s in stored("erc.json")["sheets"])
    with (root/"bom.csv").open() as f:
        assert {r[0] for r in list(csv.reader(f))[1:]} == {"R1","R2"}
    sense = ET.parse(root/"net.xml").findall(".//net[@name='/SENSE']/node")
    assert {(p.get("ref"),p.get("pin")) for p in sense} == {("R1","2"),("R2","1")}
    board = result("cad","inspect","board.step")
    # KiCad's board-only STEP contains the 1.52 mm substrate of the 1.6 mm stackup.
    assert board["solids"] == 1 and math.isclose(board["solidVolumeMm3"], 20 * 10 * 1.52, rel_tol=1e-7)

    # Apply the same integer basis-point limit and both observed outcomes to the HDL comparator.
    def bp(frac):
        return round(10000*frac)
    (root/"inspection.sv").write_text(f"""
module disposition(input logic [15:0] observed, input logic [15:0] limit, output logic hold);
  assign hold = observed > limit;
endmodule
module tb;
  logic [15:0] observation;
  wire hold;
  disposition monitor(observation,16'd{bp(inspection["maxSamplePorosityFraction"])},hold);
  initial begin
    observation = 16'd{bp(feedback["weightedPorosityFraction"])}; #1; if (!hold) $fatal(1,"lot A");
    observation = 16'd{bp(passed["weightedPorosityFraction"])}; #1; if (hold) $fatal(1,"lot B");
    $display("PANAI LOT A HOLD / LOT B WITHIN LIMIT"); $finish;
  end
endmodule
""")
    simulation = result("hdl",args.backend,args.compiler,"tb","hdl-run","inspection.sv")
    assert simulation == {"backend":args.backend,"compileExit":0,"simulationExit":0}
    assert "PANAI LOT A HOLD / LOT B WITHIN LIMIT" in (root/"hdl-run/simulation.log").read_text()

    vcs = root/"revisions"
    vcs.mkdir()
    run("vcs","init",vcs)
    for rev, plan_path, feedback_path in (("A","plan-A.json","review-A/feedback.json"),
                                         ("B","review-A/next-plan.json","review-B/feedback.json")):
        shutil.copyfile(root/plan_path, vcs/"plan.json")
        shutil.copyfile(root/feedback_path, vcs/"feedback.json")
        run("vcs","stage",vcs,"plan.json","feedback.json")
        run("vcs","commit",vcs,"Inspection "+rev)
    history = run("vcs","history",vcs).splitlines()
    assert len(history) == 2 and history[0].endswith("Inspection B") and history[1].endswith("Inspection A")
    pdm("init")
    eda_inputs = ("logic.kicad_sch","logic.kicad_pro","board.kicad_pcb","board.kicad_pro","sym-lib-table",
                  "fp-lib-table","PanAI.kicad_sym","PanAI.pretty/R_2Pad.kicad_mod")
    bundle("circuit.zip", {**{n:source/"eda"/n for n in eda_inputs}, **{n:root/n for n in ("bom.csv","erc.json","drc.json")}})
    checkin("Circuit",0,"circuit.zip")
    checkin("PCB",0,"board.step","Circuit",1,1)
    checkin("Netlist",0,"net.xml","Circuit",1,1)
    checkin("HDL",0,"inspection.sv")
    checkin("RTL-result",0,"hdl-run/result.json","HDL",1,1)
    for index, (rev, plan_path) in enumerate((("A","plan-A.json"),("B","review-A/next-plan.json"))):
        released_study = root/f"lot-{rev}"
        study_files = stored(f"lot-{rev}/study.json")["sha256"]
        bundle(f"study-{rev}.zip",{n:released_study/n for n in study_files})
        inspection_files = {"source.json":root/f"inspection-{rev}.json"}
        if rev == "A":
            inspection_files["mask.u8"] = root/"mask.u8"
        bundle(f"source-{rev}.zip",inspection_files)
        write(f"baseline-{rev}.json",{"workOrder":stored(f"lot-{rev}/study.json")["workOrder"],
              "gitCommit":history[1-index].split()[0], "studySha256":sha(released_study/"study.json"),
              "feedbackSha256":sha(root/f"review-{rev}/feedback.json"),"hdlBackend":args.backend})
        checkin("Recipe",index,plan_path)
        checkin("Solver-artifacts",index,f"study-{rev}.zip","Recipe",index+1,1)
        checkin("Study",index,f"lot-{rev}/study.json","Solver-artifacts",index+1,1)
        checkin("Original-inspection",index,f"source-{rev}.zip")
        checkin("Inspection",index,f"review-{rev}/feedback.json","Study",index+1,1,"Original-inspection",index+1,1)
        checkin("Qualification",index,f"baseline-{rev}.json","Inspection",index+1,1,"PCB",1,1,"Netlist",1,1,
                "HDL",1,1,"RTL-result",1,1)
        baseline = pdm("release",f"release-{rev}","Qualification",index+1)
        assert baseline == pdm("manifest",f"release-{rev}") and len(baseline["parts"]) == 11
    pdm("checkout","Study",1,"restored-study.json")
    assert sha(root/"restored-study.json") == inspection["studySha256"]
    assert {r["part"] for r in pdm("where-used","Recipe",1,"--recursive")["references"]} == {
        "Solver-artifacts","Study","Inspection","Qualification"}
    summary = {"backend":args.backend,"fillDurationS":plan["fill"]["durationS"],
               "boardVolumeMm3":board["solidVolumeMm3"],"pdmRevisions":2,
               "gitCommits":len(history),"publicInspectionFractions":real,
               "lots":[{"order":s["workOrder"], "gateAreaMm2":s["processDesign"]["gateAreaMm2"],
                        "tetrahedra":s["mesh"]["tetrahedra"], "fillFraction":s["filling"]["filledFraction"],
                        "finalLiquidFraction":s["cooling"]["liquidFraction"], "enthalpyAtTransferJ":s["cooling"]["initialEnthalpyJ"],
                        "measuredPorosityFraction":f["weightedPorosityFraction"], "disposition":f["disposition"]}
                       for s,f in [(first,feedback),(second,passed)]]}
    write("qualification.json",summary)
    print(json.dumps(summary))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("engine", type=lambda p: Path(p).resolve(strict=True))
    parser.add_argument("foam", type=lambda p: Path(p).resolve(strict=True))
    parser.add_argument("backend", choices=("verilator","synopsys-vcs"))
    parser.add_argument("compiler", type=lambda p: Path(p).resolve(strict=True))
    parser.add_argument("--short", action="store_true", help="exercise transfer from a partially filled mold")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.output:
        args.output.mkdir()
        qualify(args.output.resolve(), args)
    else:
        with tempfile.TemporaryDirectory(dir=".") as scratch:
            qualify(Path(scratch).resolve(), args)

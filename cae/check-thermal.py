"""Check the latent-heat interval against an independent uniform cooling solution."""
import csv
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile

tool, source = sys.argv[1:]
with tempfile.TemporaryDirectory(dir=".") as temporary:
    folder = Path(temporary)
    job = folder / "cooling"
    sample = folder / "bar-meters.mesh"
    before, vertices = Path(source).read_text().split("vertices\n", 1)
    header, boundaries = before.split("boundary\n", 1)
    rows = boundaries.strip().splitlines()
    wall = "\n".join(["6", *["3 " + row.split(" ", 1)[1] for row in rows[1:]]])
    lines = vertices.strip().splitlines()
    points = "\n".join(" ".join(str(float(x) / 1000) for x in line.split()) for line in lines[2:])
    sample.write_text(header + "boundary\n" + wall + "\n\nvertices\n8\n3\n" + points + "\n")
    alloy = folder / "alloy.txt"
    alloy.write_text("1000 100 1 300 320 10000\n")
    command = [tool, sample, job, "3", "340", "280", "100", "7", "0.005", alloy]
    result = subprocess.run(command, check=True, capture_output=True, text=True, timeout=25)
    receipt = json.loads(result.stdout)
    with (job / "cooling.csv").open() as file:
        trace = [{key: float(value) for key, value in row.items()} for row in csv.DictReader(file)]
    assert math.isclose(receipt["metalVolumeM3"], 1e-5)
    assert len(trace) == receipt["steps"] + 1
    assert (job / "temperature.gf").is_file() and (job / "liquid-fraction.gf").is_file()
    first, last = trace[0], trace[-1]
    ratio = 2 * (1/.1 + 1/.01 + 1/.01)
    liquid_rate = 100 * ratio / (1000 * 100)
    mushy_rate = 100 * ratio / (1000 * (100 + 10000/20))
    liquid_time = math.log((340-280)/(320-280)) / liquid_rate
    exact = 280 + (320-280) * math.exp(-(7-liquid_time)*mushy_rate)
    assert abs(last["mean_K"] - exact) < .03, (last, exact)
    assert abs(last["liquid_fraction"] - (exact-300)/20) < .002
    assert receipt["firstSolidifiedVolumeFraction"] == 0 and receipt["latestFirstSolidificationS"] == -1
    assert last["heat_lost_J"] > 0 and math.isclose(
        first["energy_J"], last["energy_J"] + last["heat_lost_J"], rel_tol=1e-9)
    snapshot = (job / "cooling.csv").read_bytes()
    assert subprocess.run(command, capture_output=True, timeout=25).returncode == 65
    assert (job / "cooling.csv").read_bytes() == snapshot
    tabulated = folder / "tabulated"
    phase = folder / "phase.txt"
    phase.write_text("PANAI_LIQUID_MASS_CURVE 1\n800 0\n847 0\n852 0.5\n890 0.99\n905 1\n")
    curve_command = [tool, sample, tabulated, "3", "930", "800", "100", "9", "0.005", alloy,
                     "--liquid-mass-curve", phase]
    curve_receipt = json.loads(subprocess.check_output(curve_command, text=True, timeout=25))
    with (tabulated / "cooling.csv").open() as file:
        curve_trace = [{key: float(value) for key, value in row.items()} for row in csv.DictReader(file)]
    assert curve_receipt["liquidMassCurvePoints"] == 5
    assert curve_receipt["curveSolidK"] == 847 and curve_receipt["curveLiquidK"] == 905
    assert (tabulated / "liquid-mass-curve.txt").is_file()
    remaining = 9.
    curve_exact = 930.
    for lower, cp in ((905, 100), (890, 100+10000*.01/15), (852, 100+10000*.49/38),
                      (847, 100+10000*.5/5)):
        rate = 100 * ratio / (1000 * cp)
        crossing = math.log((curve_exact-800)/(lower-800)) / rate
        if remaining <= crossing:
            curve_exact = 800 + (curve_exact-800)*math.exp(-remaining*rate)
            break
        remaining -= crossing
        curve_exact = lower
    else:
        curve_exact = 800 + (curve_exact-800)*math.exp(-remaining*liquid_rate)
    assert abs(curve_trace[-1]["mean_K"] - curve_exact) < .08
    initial, final = curve_trace[0], curve_trace[-1]
    assert math.isclose(initial["energy_J"], final["energy_J"] + final["heat_lost_J"], rel_tol=1e-9)
    bad_phase = folder / "bad-phase"
    phase.write_text("PANAI_LIQUID_MASS_CURVE 1\n800 0\n850 0.7\n890 0.4\n905 1\n")
    curve_command[2] = bad_phase
    assert subprocess.run(curve_command, capture_output=True, timeout=25).returncode == 65
    assert not bad_phase.exists()
    complete = folder / "solid"
    result = subprocess.run([tool, sample, complete, "3", "340", "280", "100", "13", "0.005", alloy],
                            check=True, capture_output=True, text=True, timeout=25)
    finished = json.loads(result.stdout)
    expected_time = liquid_time + math.log((320-280)/(300-280)) / mushy_rate
    assert abs(finished["firstSolidifiedVolumeFraction"] - 1) < 1e-12
    assert abs(finished["latestFirstSolidificationS"] - expected_time) < .02
    assert (complete / "first-solidification-s.gf").is_file()
    risk_job = folder / "screened"
    risk = subprocess.run([tool, sample, risk_job, "3", "340", "280", "100", "7", "0.005", alloy,
                           "--niyama", "310", "1"], check=True, capture_output=True, text=True, timeout=25)
    screen = json.loads(risk.stdout)
    # Uniform cooling has a zero gradient and crosses the evaluation temperature throughout.
    assert abs(screen["niyamaScreenedVolumeFraction"] - 1) < 1e-12
    assert abs(screen["niyamaFlaggedVolumeFraction"] - 1) < 1e-12
    assert (risk_job / "niyama.gf").is_file() and (risk_job / "shrinkage-screen.gf").is_file()
    curve = folder / "curve.csv"
    curve.write_text("niyama_sqrt_Ks_per_m,porosity_fraction\n0,0.03\n1,0.03\n1000,0\n")
    forecast = [tool, sample, folder / "pores", "3", "340", "280", "100", "7", "0.005", alloy,
                "--niyama", "310", "1", "--porosity-curve", curve]
    def predicted(args):
        return json.loads(subprocess.check_output(args, text=True, timeout=25))
    pore = predicted(forecast)
    assert math.isclose(pore["calibrationCoverageFraction"], 1, abs_tol=1e-10)
    assert math.isclose(pore["predictedPoreVolumeInRegionM3"], 0.03*pore["metalVolumeM3"], rel_tol=1e-9)
    forecast[2] = folder / "outside-calibration"
    curve.write_text("niyama_sqrt_Ks_per_m,porosity_fraction\n1,0.03\n1000,0\n")
    assert predicted(forecast)["predictedPoreVolumeInRegionM3"] is None

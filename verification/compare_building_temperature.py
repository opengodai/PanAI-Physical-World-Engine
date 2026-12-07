"""Compare actual building temperature observations against a thermal-network CSV."""
import argparse
import csv
import json
import math
from pathlib import Path


def read_temperatures(path, origin=None):
    values = {}
    with path.open(newline="") as stream:
        reader = csv.DictReader(stream)
        required = {"timeSeconds", "assetId", "temperatureK"}
        if origin is not None:
            required.add("originUtc")
        if not required.issubset(reader.fieldnames or []):
            raise ValueError("Expected timeSeconds, assetId and temperatureK columns")
        for row in reader:
            if origin is not None and row["originUtc"] != origin:
                raise ValueError("Observation clock origin does not match the simulation")
            t, temp = float(row["timeSeconds"]), float(row["temperatureK"])
            name = row["assetId"]
            if not math.isfinite(t) or t < 0 or not 200 <= temp <= 600 or not name or name != name.strip():
                raise ValueError("Invalid building observation or state sample")
            key = (t, name)
            if key in values:
                raise ValueError("Duplicate building temperature sample")
            values[key] = temp
    if not values:
        raise ValueError("No temperature samples")
    return values


def compare(simulated, observed, result):
    clock=json.loads(result.read_text())["physicalState"]["clock"]
    prediction = read_temperatures(simulated)
    measurement = read_temperatures(observed, clock["originUtc"])
    if max(t for t,_ in prediction)!=clock["elapsedSeconds"]:
        raise ValueError("Simulation CSV final time does not match its result clock")
    if not measurement.keys() <= prediction.keys():
        raise ValueError("Observation has no exact simulation clock/asset match")
    errors = [prediction[key]-value for key, value in measurement.items()]
    count = len(errors)
    return {"originUtc":clock["originUtc"], "matchedSamples":count, "simulationSamples":len(prediction),
            "meanBiasK":math.fsum(errors)/count,
            "meanAbsoluteErrorK":math.fsum(map(abs,errors))/count,
            "rmseK":math.sqrt(math.fsum(x*x for x in errors)/count),
            "maximumAbsoluteErrorK":max(map(abs,errors))}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("simulated",type=Path)
    parser.add_argument("observed",type=Path)
    parser.add_argument("result",type=Path)
    args=parser.parse_args()
    print(json.dumps(compare(args.simulated,args.observed,args.result),indent=2))

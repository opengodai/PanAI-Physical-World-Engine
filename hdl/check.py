"""Verify runner semantics and, when supplied, execute a real HDL backend."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

engine, *real = sys.argv[1:]
with tempfile.TemporaryDirectory(dir=".") as folder:
    root = Path(folder).resolve()
    # Keep whitespace and a leading dash in the original filename to exercise argv handling.
    tb = root / "- test bench.sv"
    tb.write_text("""
module tb;
  logic [3:0] a, b;
  wire [3:0] sum = a + b;
  initial begin
    a = 4'd3;
    b = 4'd4;
    #1;
    if (sum !== 4'd7) $fatal(1, "Incorrect sum");
    $display("PANAI HDL PASS");
    $finish;
  end
endmodule
""")

    def mock(name, body):
        path = root / name
        path.write_text(f"#!{sys.executable}\n{body}\n")
        path.chmod(0o700)
        return path

    if real:
        backend, tool = real
    else:
        backend = "synopsys-vcs"
        tool = mock("vcs-fixture", f"""
from pathlib import Path
import sys
assert sys.argv[1:] == ["-full64", "-sverilog", "-top", "tb", "-o", "simv", {str(tb)!r}]
simulator = Path("simv")
simulator.write_text({("#!" + sys.executable + "\nprint('PANAI HDL PASS')\n")!r})
simulator.chmod(0o700)
print("compile fixture")
""")

    def run(tool, name, source=tb):
        target = root / name
        result = subprocess.run([engine, "hdl", backend, tool, "tb", target, source],
                                capture_output=True, text=True, timeout=100)
        return result, target

    job = "successful_job" if backend == "verilator" else "successful job"
    result, output = run(tool, job)
    if result.returncode != 0:
        raise RuntimeError(result.stderr + (output / "compile.log").read_text(errors="replace")[-3000:])
    receipt = {"backend": backend, "compileExit": 0, "simulationExit": 0}
    assert json.loads(result.stdout) == receipt
    assert json.loads((output / "result.json").read_text()) == receipt
    assert "PANAI HDL PASS" in (output / "simulation.log").read_text()
    assert run(tool, job)[0].returncode == 65
    if not real:
        bad = mock("rejected-vcs", "import sys; print('compile failed'); sys.exit(24)")
        result, output = run(bad, "rejected job")
        assert result.returncode == 24
        assert json.loads(result.stdout)["simulationExit"] is None
        assert "compile failed" in (output / "compile.log").read_text()
        assert not (output / "simulation.log").exists()

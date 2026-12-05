"""Compare the six-axis engraving trajectory with native Pinocchio RNEA."""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pinocchio as pin

from check_engraving_inverse_dynamics import (
    GEOMETRY_M, GRAVITY_WORLD, LINK_INERTIA_KG_M2, LINK_MASS_KG,
    MAX_ABSOLUTE_ERROR_NM, MAX_RMSE_NM, independent_kinematics,
    inverse_dynamics, reconstruct_inputs, summarize_errors,
)


def build_model(assumptions):
    masses=np.asarray(assumptions["linkMassKg"])
    inertias=np.asarray(assumptions["linkInertiaKgM2"])
    if not np.array_equal(masses,LINK_MASS_KG) or not np.array_equal(inertias,LINK_INERTIA_KG_M2):
        raise ValueError("Reference link parameters changed")
    g=GEOMETRY_M
    placement=[[0,0,0],[g["shoulderOffset"],0,g["shoulderZ"]],
               [g["upperArm"],0,0],[g["forearm"],0,0],[0,0,0],[0,0,0]]
    centers=[[g["shoulderOffset"]/2,0,g["shoulderZ"]/2],[g["upperArm"]/2,0,0],
             [g["forearm"]/2,0,0],[0,0,0],[0,0,0],[g["flange"]+g["tool"]/2,0,0]]
    axes=(pin.JointModelRZ(),pin.JointModelRY(),pin.JointModelRY(),
          pin.JointModelRX(),pin.JointModelRY(),pin.JointModelRX())
    model=pin.Model()
    parent=0
    for index,(axis,origin,center) in enumerate(zip(axes,placement,centers,strict=True)):
        parent=model.addJoint(parent,axis,pin.SE3(np.eye(3),np.asarray(origin,dtype=float)),f"J{index+1}")
        model.appendBodyToJoint(parent,pin.Inertia(masses[index],np.asarray(center,dtype=float),
                                                  np.diag(inertias[index])),pin.SE3.Identity())
    model.gravity.linear=GRAVITY_WORLD
    return model,np.array([g["flange"]+g["tool"],0.,0.])


def torque(model, data, tcp_local, q, dq, ddq, force, moment):
    pin.forwardKinematics(model,data,q)
    pose=data.oMi[-1]
    local_force=pose.rotation.T@force
    local_moment=pose.rotation.T@moment + np.cross(tcp_local,local_force)
    external=[pin.Force.Zero() for _ in range(model.njoints)]
    external[-1]=pin.Force(local_force,local_moment)
    return np.asarray(pin.rnea(model,data,q,dq,ddq,external)).copy()


def compare_case(case, source_trajectory, assumptions, model, tcp):
    trace=case["trace"]
    times=np.asarray(trace["timeS"])
    q,dq,ddq,forces,moments=reconstruct_inputs(source_trajectory,assumptions,
        case["speedFactor"],times,case["effectiveEngagementRatio"])
    data=model.createData()
    actual=np.asarray(trace["jointTorqueNm"])
    zero=np.zeros(6)
    no_force=np.zeros(3)
    predicted=np.array([torque(model,data,tcp,*inputs)
                        for inputs in zip(q,dq,ddq,forces,moments,strict=True)])
    full=summarize_errors(actual,predicted,times)
    for joint,error in enumerate(full.values()):
        index=int(np.argmax(np.abs(actual[:,joint]-predicted[:,joint])))
        error["worstState"]={"sampleIndex":index,"qRad":q[index].tolist(),
                             "dqRadS":dq[index].tolist(),"ddqRadS2":ddq[index].tolist(),
                             "tcpForceWorldN":forces[index].tolist(),
                             "tcpMomentWorldNm":moments[index].tolist()}
    static=[]
    for i in (0,len(times)//2,len(times)-1):
        pin.forwardKinematics(model,data,q[i])
        position=data.oMi[-1].act(tcp)
        _,_,expected_tcp=independent_kinematics(q[i])
        gravity=torque(model,data,tcp,q[i],zero,zero,no_force,no_force)
        known_force=np.array([20.,-15.,35.])
        known_moment=np.array([1.2,-.7,.9])
        loaded=torque(model,data,tcp,q[i],zero,zero,known_force,known_moment)
        independent=inverse_dynamics(q[i],zero,zero,known_force,known_moment)
        static.append({"timeS":float(times[i]),"tcpErrorM":float(np.linalg.norm(position-expected_tcp)),
                       "gravityMaxErrorNm":float(np.max(np.abs(gravity-np.array(trace["gravityTorqueNm"][i])))),
                       "knownWrenchMaxErrorNm":float(np.max(np.abs(loaded-independent)))})
    zero_cut=np.where(np.linalg.norm(forces,axis=1)<1e-8)[0]
    free=summarize_errors(actual[zero_cut],predicted[zero_cut],times[zero_cut])
    index=int(np.argmax(np.linalg.norm(forces,axis=1)))
    wrong=torque(model,data,tcp,q[index],dq[index],ddq[index],-forces[index],moments[index])
    injection=float(np.max(np.abs(wrong-actual[index])))
    report={"samples":len(times),
            "perJoint":full,"unloadedPerJoint":free,"unloadedSamples":len(zero_cut),"static":static,
            "forceSignInjectionNm":injection,
            "limits":{"rmseNm":MAX_RMSE_NM,"maxAbsoluteErrorNm":MAX_ABSOLUTE_ERROR_NM},
            "overallPassed":all(x["passed"] for x in full.values()) and all(x["passed"] for x in free.values())
            and injection>MAX_ABSOLUTE_ERROR_NM and all(x["tcpErrorM"]<1e-9 and x["gravityMaxErrorNm"]<1e-7
            and x["knownWrenchMaxErrorNm"]<1e-7 for x in static)}
    return report


def run(source):
    document=json.loads(source.read_bytes())
    assumptions=document["assumptions"]
    model,tcp=build_model(assumptions)
    cases={}
    for name,case in document["cases"].items():
        source_key="higherCurvatureTrajectory" if name=="higher curvature" else "sourceTrajectory"
        if source_key not in document:
            continue
        cases[name]=compare_case(case,document[source_key],assumptions,model,tcp)
    return {"schema":"panai.engraving-pinocchio-rnea.v1","pinocchioVersion":pin.__version__,
            "inputSha256":hashlib.sha256(source.read_bytes()).hexdigest(),"cases":cases,
            "samples":sum(c["samples"] for c in cases.values()),
            "overallPassed":len(cases)==len(document["cases"]) and all(c["overallPassed"] for c in cases.values())}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source",type=Path)
    parser.add_argument("output",type=Path)
    args=parser.parse_args()
    result=run(args.source)
    with args.output.open("x") as stream:
        json.dump(result,stream,indent=2,allow_nan=False)
    if not result["overallPassed"]:
        raise SystemExit(1)

const vehicle = { massKg: 2114, wheelbaseM: 3.487, frontShare: .53, chassisCgM: .77,
  payloadPositionM: .65, payloadHeightM: 1.13, rollingResistance: .018, dragAreaM2: 1.26,
  airDensityKgM3: 1.225, axleSpringNPerM: [72000, 77000] };
const pace = [[0,0],[3,0],[12,12],[24,12],[33,0],[36,0]];
const gravity = 9.80665;

export function simulate(payloadKg, gradePercent) {
  if (!Number.isFinite(payloadKg) || payloadKg < 0 || payloadKg > 400 ||
      !Number.isFinite(gradePercent) || Math.abs(gradePercent) > 12) {
    throw new RangeError("载重或坡度超出算例范围");
  }
  const mass = vehicle.massKg + payloadKg;
  const cgHeight = (vehicle.massKg*vehicle.chassisCgM + payloadKg*vehicle.payloadHeightM)/mass;
  const rearToCg = (vehicle.massKg*vehicle.frontShare*vehicle.wheelbaseM +
    payloadKg*vehicle.payloadPositionM)/mass;
  const theta = Math.atan(gradePercent/100);
  const normal = mass*gravity*Math.cos(theta);
  const unloadedFront = vehicle.massKg*gravity*vehicle.frontShare;
  const unloadedRear = vehicle.massKg*gravity-unloadedFront;
  let driveJ = 0, brakeJ = 0, distanceM = 0, index = 0;
  const dt = .1;
  const stepCount = Math.round(pace.at(-1)[0]/dt);
  const frames = [];
  for (let i=0; i<=stepCount; i++) {
    const timeS = i*dt;
    while (index < pace.length-2 && timeS >= pace[index+1][0]) index++;
    const [[start, initial], [end, final]] = pace.slice(index,index+2);
    const acceleration = (final-initial)/(end-start);
    const speed = Math.max(0, initial+acceleration*(timeS-start));
    const front = (normal*rearToCg - mass*cgHeight*(acceleration+gravity*Math.sin(theta)))/vehicle.wheelbaseM;
    const rear = normal-front;
    if (front < 0 || rear < 0) throw new RangeError("此工况的轮胎已失去地面接触");
    const [frontSpring, rearSpring] = vehicle.axleSpringNPerM;
    const frontCompressionM = (front-unloadedFront)/frontSpring;
    const rearCompressionM = (rear-unloadedRear)/rearSpring;
    const pitch = Math.atan2(rearCompressionM-frontCompressionM, vehicle.wheelbaseM);
    if (i > 0) {
      const previous = frames.at(-1).speedMps;
      const midpoint = (speed+previous)/2;
      const requiredForce = mass*((speed-previous)/dt+gravity*Math.sin(theta)) +
        vehicle.rollingResistance*normal + .5*vehicle.airDensityKgM3*vehicle.dragAreaM2*midpoint**2;
      const work = requiredForce*midpoint*dt;
      driveJ += Math.max(0,work);
      brakeJ += Math.max(0,-work);
      distanceM += midpoint*dt;
    }
    frames.push({timeS,speedMps:speed,pitchRad:pitch,roadAngleRad:theta,distanceM,
      wheelLoadsN:[front/2,front/2,rear/2,rear/2], driveKwh:driveJ/3.6e6, brakeKwh:brakeJ/3.6e6});
  }
  return {schema:"panai.gladiator-road.v1", variant:"2024 Sport automatic 4×4", payloadKg,gradePercent,
    parameters:vehicle, stepS:dt, targetSpeedMpsByTimeS:pace, wheelOrder:["FL","FR","RL","RR"], frames};
}

const sub = (a,b) => a.map((v,i) => v-b[i]);
const cross = (a,b) => [a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]];
const normalize = a => a.map(v => v/Math.hypot(...a));
const rgb = hex => hex.slice(1).match(/../g).map(x => parseInt(x,16)/255);

function truckMesh() {
  const pieces = {exterior:[], interior:[], wheels:[], road:[]};
  let target = pieces.exterior;
  const paint = null, trim = "#24282b", liner = "#363c3b", glass = "#4b6268";
  const steel = "#949a9a", tire = "#222526", seat = "#4b433b";
  function face(points, color) {
    const normal = normalize(cross(sub(points[1],points[0]),sub(points[2],points[0])));
    const material = color ? [...rgb(color),0] : [0,0,0,1];
    for (let i=1; i<points.length-1; i++)
      for (const v of [points[0],points[i],points[i+1]]) target.push(...v,...normal,...material);
  }
  function hull(rear, front, color) {
    face(rear,color);
    face([...front].reverse(),color);
    for (let i=0;i<rear.length;i++) {
      const j=(i+1)%rear.length;
      face([rear[j],rear[i],front[i],front[j]],color);
    }
  }
  function box(x,y,z,dx,dy,dz,color, bevel=0) {
    const lo=y-dy/2, hi=y+dy/2, floor=z-dz/2, top=z+dz/2;
    const contour=bevel ? [[lo+bevel,floor],[lo,floor+bevel],[lo,top-bevel],[lo+bevel,top],
      [hi-bevel,top],[hi,top-bevel],[hi,floor+bevel],[hi-bevel,floor]] :
      [[lo,floor],[lo,top],[hi,top],[hi,floor]];
    hull(contour.map(([w,h])=>[x-dx/2,w,h]),contour.map(([w,h])=>[x+dx/2,w,h]),color);
  }
  function cylinder(center, radius, depth, axis, color, segments=36) {
    const plane = axis===0 ? [1,2] : [2,0];
    const ring = shift => Array.from({length:segments},(_,i)=>{
      const angle=-2*Math.PI*i/segments, point=[...center];
      point[axis]+=shift;
      point[plane[0]]+=radius*Math.cos(angle);
      point[plane[1]]+=radius*Math.sin(angle);
      return point;
    });
    hull(ring(-depth/2),ring(depth/2),color);
  }
  box(0,0,.67,5.33,1.5,.30,trim,.04);
  box(0,0,.91,5.36,1.67,.27,paint,.045);
  box(1.86,0,1.35,1.84,1.49,.24,paint,.074);
  box(2.735,0,1.16,.15,1.52,.54,paint,.058);
  box(2.78,0,.76,.23,1.86,.20,trim,.048);
  box(-2.75,0,.76,.23,1.88,.22,trim,.048);
  for(let i=-3;i<=3;i++) box(2.821,i*.134,1.21,.018,.075,.26,trim,.015);
  box(.02,0,1.17,1.92,1.63,.40,paint,.046);
  box(0,0,1.89,1.84,1.54,.14,trim,.025);
  box(-1.82,0,1.04,1.79,1.61,.10,liner);
  box(-2.68,0,1.28,.115,1.62,.43,paint,.035);
  box(-2.744,0,1.37,.03,.31,.06,trim);
  face([[1.00,-.74,1.44],[1.00,.74,1.44],[.87,.70,1.82],[.87,-.70,1.82]],glass);
  face([[-.91,.74,1.44],[-.91,-.74,1.44],[-.89,-.71,1.82],[-.89,.71,1.82]],glass);
  for (const side of [-1,1]) {
    cylinder([2.817,side*.607,1.22],.137,.041,0,trim);
    cylinder([2.843,side*.607,1.22],.113,.032,0,"#e4e4cb");
    box(2.54,side*.825,1.03,.24,.06,.055,"#d59c49");
    box(-2.73,side*.746,1.31,.055,.20,.245,"#8b3037",.02);
    box(-1.82,side*.818,1.26,1.72,.137,.46,paint,.025);
    box(-1.82,side*.818,1.51,1.74,.157,.06,trim);
    box(.96,side*.917,1.49,.17,.205,.128,trim,.032);
    box(.03,side*.917,.65,1.91,.13,.075,trim,.015);
    for(const x of [-.47,.46]){
      const y=side*.806;
      const facet=[[x-.42,y,1.41],[x+.42,y,1.41],[x+.38,side*.752,1.81],[x-.39,side*.752,1.81]];
      face(side<0?facet:[...facet].reverse(),glass);
      box(x-.23,side*.827,1.26,.13,.044,.052,trim);
      box(x-.465,side*.807,1.57,.052,.053,.50,trim);
    }
    for (const x of [-vehicle.wheelbaseM/2,vehicle.wheelbaseM/2]){
      for(let j=0;j<14;j++){
        const angle=Math.PI*j/13;
        box(x+.49*Math.cos(angle),side*.86,.43+.49*Math.sin(angle),.148,.24,.092,trim,.025);
      }
      target=pieces.wheels;
      cylinder([x,side*.918,.42],.417,.273,1,tire,44);
      cylinder([x,side*1.060,.42],.273,.031,1,trim);
      cylinder([x,side*1.082,.42],.218,.026,1,steel);
      cylinder([x,side*1.098,.42],.102,.022,1,trim);
      for(let lug=0;lug<6;lug++){
        const angle=Math.PI*lug/3;
        cylinder([x+.117*Math.sin(angle),side*1.101,.42+.117*Math.cos(angle)],.018,.021,1,"#d0d2cb",10);
      }
      target=pieces.exterior;
    }
  }
  target=pieces.interior;
  box(.03,0,.92,1.91,1.59,.25,paint,.035);
  box(.04,0,1.057,1.78,1.45,.06,liner);
  box(.83,0,1.34,.32,1.43,.24,trim,.038);
  box(.648,0,1.45,.026,.46,.161,"#537480",.012);
  box(.30,0,1.16,.52,.17,.15,trim,.036);
  cylinder([.63,-.41,1.41],.169,.048,0,trim);
  cylinder([.602,-.41,1.41],.087,.035,0,steel);
  for(const y of [-.40,.40]){
    box(.27,y,1.16,.57,.54,.18,seat,.048);
    box(-.013,y,1.41,.15,.52,.55,seat,.052);
    box(-.013,y,1.74,.16,.26,.16,trim,.04);
  }
  box(-.56,0,1.15,.52,1.39,.18,seat,.043);
  box(-.83,0,1.40,.12,1.35,.54,seat,.040);
  target=pieces.road;
  box(0,0,-.032,180,5.7,.062,"#3a4442");
  for(let x=-25;x<=25;x+=2.3) box(x,1.86,.003,.98,.054,.004,"#a8aa8c");
  return pieces;
}

function makeRenderer(canvas) {
  const gl = canvas.getContext("webgl", {antialias:true, alpha:true});
  if(!gl) return null;
  const shader = (type,body) => {
    const sh=gl.createShader(type);
    gl.shaderSource(sh,body);gl.compileShader(sh);
    if(!gl.getShaderParameter(sh,gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(sh));
    return sh;
  };
  const program=gl.createProgram();
  gl.attachShader(program,shader(gl.VERTEX_SHADER,`
    attribute vec3 aPosition,aNormal;attribute vec4 aMaterial;
    uniform vec3 eye,right,up,forward,paint;uniform vec2 scale;
    uniform float angle,pivot,shift;varying vec3 color;
    void main(){
      float c=cos(angle),s=sin(angle);
      mat3 r=mat3(c,0.,s,0.,1.,0.,-s,0.,c);
      vec3 p=vec3(shift*c,0.,pivot+shift*s)+r*(aPosition-vec3(0.,0.,pivot));
      vec3 delta=p-eye,n=normalize(r*aNormal);
      float z=dot(delta,forward);
      gl_Position=vec4(dot(delta,right)*scale.x,dot(delta,up)*scale.y,z*1.004-.401,z);
      vec3 light=normalize(vec3(.18,-.36,.91));
      float diffuse=max(dot(n,light),0.),bounce=max(dot(n,vec3(-.7,.45,.42)),0.);
      float gloss=pow(max(dot(n,normalize(light-normalize(delta))),0.),26.);
      color=mix(aMaterial.rgb,paint,aMaterial.a)*(.47+.43*diffuse+.18*bounce)+vec3(gloss*.19);
    }`));
  gl.attachShader(program,shader(gl.FRAGMENT_SHADER,`
    precision mediump float;varying vec3 color;
    void main(){gl_FragColor=vec4(color,1.);}`));
  gl.linkProgram(program);
  if(!gl.getProgramParameter(program,gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(program));
  gl.useProgram(program);
  gl.enable(gl.DEPTH_TEST);
  const uniforms=Object.fromEntries(["eye","right","up","forward","paint","scale","angle","pivot","shift"]
    .map(key=>[key,gl.getUniformLocation(program,key)]));
  const attrs=["aPosition","aNormal","aMaterial"].map(key=>gl.getAttribLocation(program,key));
  const meshes=Object.fromEntries(Object.entries(truckMesh()).map(([key,data])=>{
    const buffer=gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER,buffer);gl.bufferData(gl.ARRAY_BUFFER,new Float32Array(data),gl.STATIC_DRAW);
    return [key,{buffer,count:data.length/10}];
  }));
  return (view,frame) => {
    const dpi=Math.min(devicePixelRatio,2);
    const width=Math.max(1,Math.round(canvas.clientWidth*dpi)),height=Math.max(1,Math.round(canvas.clientHeight*dpi));
    if(canvas.width!==width || canvas.height!==height){canvas.width=width;canvas.height=height;}
    gl.viewport(0,0,width,height);gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);
    const aspect=width/height,yaw=view.yaw, elevation=view.elevation;
    const radius=(view.inside?6.8:9.8)*Math.max(1,.95/aspect);
    const center=[0,0,view.inside?1.20:1.26];
    const eye=[radius*Math.cos(yaw)*Math.cos(elevation),radius*Math.sin(yaw)*Math.cos(elevation),center[2]+radius*Math.sin(elevation)];
    const forward=normalize(sub(center,eye)),right=normalize(cross(forward,[0,0,1])),up=cross(right,forward);
    for(const [key,data] of Object.entries({eye,right,up,forward,paint:view.paint})) gl.uniform3fv(uniforms[key],data);
    gl.uniform2f(uniforms.scale,2.38/aspect,2.38);
    const draw=(key,angle,pivot=0,shift=0)=>{
      const mesh=meshes[key];gl.bindBuffer(gl.ARRAY_BUFFER,mesh.buffer);
      attrs.forEach((attribute,index)=>{
        gl.enableVertexAttribArray(attribute);
        gl.vertexAttribPointer(attribute,index===2?4:3,gl.FLOAT,false,40,index*12);
      });
      gl.uniform1f(uniforms.angle,angle);gl.uniform1f(uniforms.pivot,pivot);gl.uniform1f(uniforms.shift,shift);
      gl.drawArrays(gl.TRIANGLES,0,mesh.count);
    };
    draw("road",frame.roadAngleRad,0,-frame.distanceM%2.3);
    draw("wheels",frame.roadAngleRad);
    draw(view.inside?"interior":"exterior",frame.roadAngleRad+frame.pitchRad,.48);
  };
}

function initialize() {
  const byId = id => document.getElementById(id);
  const canvas=byId("vehicle"), timeline=byId("timeline"), play=byId("play");
  const payload=byId("payload"),grade=byId("grade"),status=byId("runStatus");
  const view={yaw:-.91,elevation:.30,inside:false,paint:rgb("#748370")};
  let render;
  try {render=makeRenderer(canvas);} catch {render=null;}
  byId("renderMessage").hidden=Boolean(render);
  const labels=["左前","右前","左后","右后"];
  const loadValues=labels.map(label=>{
    const cell=document.createElement("div"),caption=document.createElement("span"),value=document.createElement("strong");
    caption.textContent=label;cell.append(caption,value);byId("loads").append(cell);return value;
  });
  let result,frame,animation=0;
  function draw(){if(render && frame) render(view,frame);}
  function seek(index) {
    frame=result.frames[index];
    timeline.value=frame.timeS;
    byId("timeValue").value=`${frame.timeS.toFixed(1)} s`;
    byId("speed").textContent=(frame.speedMps*3.6).toFixed(1);
    byId("energy").textContent=frame.driveKwh.toFixed(3);
    byId("pitch").textContent=(frame.pitchRad*180/Math.PI).toFixed(2);
    loadValues.forEach((node,i)=>{node.textContent=`${(frame.wheelLoadsN[i]/1000).toFixed(2)} kN`;});
    draw();
  }
  function stop(){
    cancelAnimationFrame(animation);animation=0;play.textContent="播放";
  }
  function run(){
    stop();
    result=simulate(Number(payload.value),Number(grade.value));
    const total=result.frames.at(-1);
    status.textContent=`+${result.payloadKg} kg · 坡度 ${result.gradePercent}% · ${total.distanceM.toFixed(0)} m · 驱动功 ${total.driveKwh.toFixed(3)} kWh`;
    seek(0);
  }
  byId("scenario").addEventListener("submit",event=>{event.preventDefault();run();});
  for(const [input,output,unit] of [[payload,"payloadValue"," kg"],[grade,"gradeValue","%"]])
    input.addEventListener("input",()=>{byId(output).value=input.value+unit; if(!status.textContent.includes("待运行")) status.textContent+=" · 参数改动待运行";});
  timeline.addEventListener("input",()=>{stop();seek(Math.round(Number(timeline.value)/result.stepS));});
  play.addEventListener("click",()=>{
    if(animation){stop();return;}
    if(frame===result.frames.at(-1)) seek(0);
    const start=performance.now()-frame.timeS*1000;
    play.textContent="暂停";
    const advance=now=>{
      const index=Math.max(0,Math.floor((now-start)/1000/result.stepS));
      seek(Math.min(index,result.frames.length-1));
      if(index>=result.frames.length-1){stop();return;}
      animation=requestAnimationFrame(advance);
    };
    animation=requestAnimationFrame(advance);
  });
  document.querySelectorAll("[data-paint]").forEach(button=>button.addEventListener("click",()=>{
    document.querySelectorAll("[data-paint]").forEach(node=>node.setAttribute("aria-pressed",String(node===button)));
    view.paint=rgb(button.dataset.paint);draw();
  }));
  for(const [id,inside] of [["exterior",false],["interior",true]]) byId(id).addEventListener("click",()=>{
    view.inside=inside;
    view.elevation=inside?.68:.30;
    byId("exterior").setAttribute("aria-pressed",String(!inside));
    byId("interior").setAttribute("aria-pressed",String(inside));
    draw();
  });
  function rotate(delta){view.yaw+=delta;draw();}
  byId("rotateLeft").addEventListener("click",()=>rotate(-.22));
  byId("rotateRight").addEventListener("click",()=>rotate(.22));
  canvas.addEventListener("keydown",event=>{
    if(event.key==="ArrowLeft"||event.key==="ArrowRight"){event.preventDefault();rotate(event.key==="ArrowLeft"?-.15:.15);}
  });
  let pointer=null;
  canvas.addEventListener("pointerdown",event=>{pointer=event.pointerId;canvas.setPointerCapture(pointer);});
  canvas.addEventListener("pointermove",event=>{
    if(event.pointerId!==pointer)return;
    view.elevation=Math.min(1.13,Math.max(.08,view.elevation+event.movementY*.006));
    rotate(event.movementX*.008);
  });
  canvas.addEventListener("lostpointercapture",()=>{pointer=null;});
  byId("download").addEventListener("click",()=>{
    const url=URL.createObjectURL(new Blob([JSON.stringify(result,null,2)],{type:"application/json"}));
    const link=document.createElement("a");link.href=url;link.download="panai-gladiator-road.json";link.click();
    setTimeout(()=>URL.revokeObjectURL(url),1000);
  });
  const bumpPanel = byId("bump"), bumpMode = byId("bumpMode"), bumpTime = byId("bumpTime");
  let bumpData;
  function showBump() {
    if (!bumpData) return;
    const sample = bumpData.runs[bumpMode.value][Number(bumpTime.value)];
    byId("bumpClock").value = sample.timeS.toFixed(2) + " s";
    byId("bumpBody").textContent = `车速 ${sample.speedMps.toFixed(2)} m/s · 垂向加速度 ${sample.accelerationMps2.toFixed(2)} m/s² · 俯仰 ${(sample.pitchRad*180/Math.PI).toFixed(2)}°`;
    byId("bumpRows").replaceChildren(...labels.map((label, i) => {
      const row = document.createElement("tr");
      for (const value of [label, (sample.wheelLoadsN[i]/1000).toFixed(2), sample.travelMm[i].toFixed(1)]) {
        row.insertCell().textContent = value;
      }
      return row;
    }));
  }
  bumpPanel.addEventListener("toggle", async () => {
    if (!bumpPanel.open || bumpData) return;
    try {
      const response = await fetch("./vehicle-bump.json");
      if (!response.ok) throw new Error(response.statusText);
      bumpData = await response.json();
      const frames = bumpData.runs.left;
      bumpTime.max = frames.length - 1;
      bumpTime.value = frames.findIndex(f => f.frontXM >= 0);
      showBump();
    } catch { byId("bumpBody").textContent = "轨迹读取失败，请重新展开。"; }
  });
  bumpMode.addEventListener("change", showBump);
  bumpTime.addEventListener("input", showBump);
  new ResizeObserver(draw).observe(canvas);
  run();
}
if (typeof document !== "undefined") initialize();

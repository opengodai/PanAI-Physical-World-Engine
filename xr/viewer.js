import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';

const $ = selector => document.querySelector(selector);
const status = $('#status');
const viewport = $('#viewport');
const renderer = new THREE.WebGLRenderer({canvas: $('canvas'), alpha: true, antialias: true});
renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
renderer.xr.enabled = true;
const scene = new THREE.Scene();
const camera = new THREE.PerspectiveCamera(50, 1, 0.01, 1000);
const controls = new OrbitControls(camera, renderer.domElement);
const placement = new THREE.Group();
const anchor = new THREE.Group();
placement.add(anchor);
scene.add(placement, new THREE.HemisphereLight(0xf3faff, 0x647781, 2.3));
const key = new THREE.DirectionalLight(0xffffff, 2.0);
key.position.set(2, 5, 3);
scene.add(key);
const reticle = new THREE.Mesh(
  new THREE.RingGeometry(0.07, 0.085, 40).rotateX(-Math.PI / 2),
  new THREE.MeshBasicMaterial({color: 0x60dfbd}),
);
reticle.matrixAutoUpdate = false;
reticle.visible = false;
scene.add(reticle);

const manager = new THREE.LoadingManager();
manager.setURLModifier(url => {
  if (/^(blob:|data:)/i.test(url)) return url;
  throw new Error('请使用已嵌入全部资源的 GLB');
});
const loader = new GLTFLoader(manager);
const supported = new Map();
let model, modelName = '', radius = 1, revision = 0, active, opening = false, hitSource;
function buttons() {
  $('#vr').disabled = opening || (!active && (!model || !supported.get('immersive-vr'))) || active?.mode === 'immersive-ar';
  $('#ar').disabled = opening || (!active && (!model || !supported.get('immersive-ar'))) || active?.mode === 'immersive-vr';
  $('#vr').textContent = active?.mode === 'immersive-vr' ? '退出 VR' : '进入 VR';
  $('#ar').textContent = active?.mode === 'immersive-ar' ? '退出空间放置' : '空间放置';
  $('#file').disabled = opening || Boolean(active);
}
async function probe() {
  for (const mode of ['immersive-ar', 'immersive-vr']) {
    try { supported.set(mode, Boolean(await navigator.xr?.isSessionSupported(mode))); }
    catch { supported.set(mode, false); }
  }
  buttons();
}
navigator.xr?.addEventListener('devicechange', probe);
void probe();
function fit() {
  if (!model || renderer.xr.isPresenting) return;
  const vFov = THREE.MathUtils.degToRad(camera.fov);
  const hFov = 2 * Math.atan(Math.tan(vFov/2) * camera.aspect);
  const distance = 1.12 * radius / Math.sin(Math.min(hFov, vFov)/2);
  const box = new THREE.Box3().setFromObject(anchor);
  box.getCenter(controls.target);
  camera.position.copy(controls.target).addScaledVector(new THREE.Vector3(1,0.7,1).normalize(), distance);
  camera.near = Math.max(0.001, radius/10000);
  camera.far = Math.max(100, distance + radius*10);
  camera.updateProjectionMatrix();
  controls.update();
}
new ResizeObserver(() => {
  if (renderer.xr.isPresenting) return;
  const {width, height} = viewport.getBoundingClientRect();
  if (width && height) {
    renderer.setSize(width, height, false);
    camera.aspect = width/height;
    camera.updateProjectionMatrix();
    fit();
  }
}).observe(viewport);

function dispose(root) {
  const textures = new Set(), materials = new Set(), geometries = new Set();
  root.traverse(node => {
    if (node.geometry) geometries.add(node.geometry);
    for (const m of [node.material].flat()) {
      if (!m) continue;
      materials.add(m);
      for (const value of Object.values(m)) if (value?.isTexture) textures.add(value);
    }
  });
  for (const t of textures) { t.dispose(); t.source?.data?.close?.(); }
  for (const m of materials) m.dispose();
  for (const g of geometries) g.dispose();
}
$('#file').addEventListener('change', async event => {
  const file = event.target.files[0];
  if (!file) return;
  const id = ++revision;
  status.value = '正在读取模型';
  try {
    const loaded = (await loader.parseAsync(await file.arrayBuffer(), '')).scene;
    if (id !== revision) { dispose(loaded); return; }
    const box = new THREE.Box3().setFromObject(loaded);
    const sphere = box.getBoundingSphere(new THREE.Sphere());
    if (box.isEmpty() || !Number.isFinite(sphere.radius)) {
      dispose(loaded);
      throw new Error('模型缺少有效几何');
    }
    if (model) { anchor.remove(model); dispose(model); }
    model = loaded; modelName = file.name; radius = Math.max(sphere.radius, 0.01);
    anchor.position.set(-sphere.center.x, -box.min.y, -sphere.center.z);
    anchor.add(model);
    fit();
    status.value = modelName;
  } catch (error) { if (id === revision) status.value = error.message; }
  buttons();
});

function restore(session) {
  if (active?.session !== session) return;
  hitSource?.cancel(); hitSource = undefined;
  reticle.visible = false;
  placement.visible = true;
  placement.matrixAutoUpdate = true;
  placement.position.set(0,0,0); placement.quaternion.identity(); placement.scale.set(1,1,1);
  placement.updateMatrix();
  active = undefined; controls.enabled = true;
  status.value = modelName;
  buttons(); requestAnimationFrame(fit);
}
async function toggle(mode) {
  if (active) { await active.session.end(); return; }
  if (!model || opening) return;
  opening = true; buttons();
  let session;
  try {
    const ar = mode === 'immersive-ar';
    session = await navigator.xr.requestSession(mode, ar ?
      {requiredFeatures: ['hit-test'], optionalFeatures: ['local-floor', 'dom-overlay'], domOverlay: {root: document.body}} :
      {optionalFeatures: ['local-floor']});
    active = {mode, session};
    session.addEventListener('end', () => restore(session), {once:true});
    controls.enabled = false;
    renderer.xr.setReferenceSpaceType('local');
    await renderer.xr.setSession(session);
    if (ar) {
      const viewer = await session.requestReferenceSpace('viewer');
      const source = await session.requestHitTestSource({space: viewer});
      if (active?.session !== session) { source.cancel(); return; }
      hitSource = source;
      placement.visible = false;
      session.addEventListener('select', () => {
        if (reticle.visible) {
          placement.matrixAutoUpdate = false;
          placement.matrix.copy(reticle.matrix); placement.matrixWorldNeedsUpdate = true;
          placement.visible = true;
        }
      });
      status.value = '对准表面并点按放置';
    } else {
      placement.position.set(0, -1.5, -Math.max(2, 2.5*radius));
      status.value = modelName;
    }
  } catch (error) {
    if (session) { try { await session.end(); } catch {} restore(session); }
    status.value = error.message;
  } finally { opening = false; buttons(); }
}
$('#ar').onclick = () => toggle('immersive-ar');
$('#vr').onclick = () => toggle('immersive-vr');
renderer.setAnimationLoop((_, frame) => {
  if (frame && active?.mode === 'immersive-ar' && hitSource) {
    const ref = renderer.xr.getReferenceSpace();
    const pose = ref && frame.getHitTestResults(hitSource)[0]?.getPose(ref);
    reticle.visible = Boolean(pose);
    if (pose) { reticle.matrix.fromArray(pose.transform.matrix); reticle.matrixWorldNeedsUpdate = true; }
  }
  renderer.render(scene, camera);
});

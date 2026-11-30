const $=s=>document.querySelector(s), state={projects:[],jobs:[],commands:[],solvers:[],species:[],project:null,nodes:[],world:null};
async function api(path,options={}){const r=await fetch('/api/v1'+path,{headers:{'Content-Type':'application/json'},...options});const v=await r.json();if(!r.ok)throw Error(v.error||r.statusText);return v}
function esc(v){return String(v).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))}
async function load(){const [cap,p,j,s]=await Promise.all([api('/capabilities'),api('/projects'),api('/jobs'),api('/species')]);state.commands=cap.commands;state.solvers=cap.solvers;state.projects=p.projects;state.jobs=j.jobs;state.species=s.species;renderAll();renderSpecies()}
function renderSpecies(){
  const query=$('#speciesQuery').value.trim().toLowerCase();
  const labels={aquacrop:'AquaCrop 内置参数','parameter-pack':'可提交作物参数包',cohort:'批次数量与质量收支',specialized:'需接入专用模型'};
  const matches=state.species.filter(item=>[item.name,item.id,item.preset||''].some(value=>value.toLowerCase().includes(query)));
  $('#speciesList').replaceChildren(...matches.map(item=>{
    const row=document.createElement('div');
    const name=document.createElement('strong');
    name.textContent=item.name;
    const info=document.createElement('small');
    info.textContent=` ${item.id} · ${labels[item.model]}${item.preset ? ' · '+item.preset : ''}`;
    row.append(name,info);return row;
  }));
  if(!matches.length)$('#speciesList').textContent='无符合条件的物种';
}
$('#speciesQuery').oninput=renderSpecies;
function renderAll(){renderProjects();renderNodes();renderJobs();renderSolvers();renderResults()}
function renderProjects(){$('#projects').innerHTML=state.projects.map(p=>`<div class="project ${state.project?.id===p.id?'active':''}" data-id="${p.id}"><b>${esc(p.name)}</b><small>${p.id}</small></div>`).join('')||'<div class="empty">尚无项目</div>';document.querySelectorAll('.project').forEach(e=>e.onclick=()=>selectProject(e.dataset.id))}
async function selectProject(id){
  state.project=state.projects.find(p=>p.id===id);state.world=null;renderProjects();
  $('#worldDocument').value='';$('#worldStatus').textContent='正在加载世界';
  const [t, world]=await Promise.all([api(`/projects/${id}/tree`),api(`/projects/${id}/world`)]);
  if(state.project?.id!==id)return;
  $('#tree').className='tree';$('#tree').innerHTML=t.nodes.map(n=>`<div title="${esc(n.path)}">${esc(n.name)} <small>${n.size} B</small></div>`).join('')||'<div class="empty">暂无成果文件</div>';
  renderWorld(world);
}
function renderWorld(stateOfWorld){
  state.world=stateOfWorld;
  const world=stateOfWorld.world || {schemaVersion:1,referenceFrame:{type:'local-cartesian',origin:state.project.id},assets:[],observations:[]};
  $('#worldDocument').value=JSON.stringify(world,null,2);
  $('#worldStatus').textContent=stateOfWorld.revision ?
    `版本 ${stateOfWorld.revision.slice(0,12)} · ${world.assets.length} 个资产 · ${world.observations.length} 条观测` : '尚无已保存的世界版本';
}
$('#reloadWorld').onclick=async()=>{
  const id=state.project?.id;if(!id)return;
  try{const world=await api(`/projects/${id}/world`);if(state.project?.id===id)renderWorld(world)}
  catch(error){$('#worldStatus').textContent=error.message}
};
$('#saveWorld').onclick=async()=>{
  const id=state.project?.id;if(!id||!state.world)return;
  try{
    const world=JSON.parse($('#worldDocument').value);
    const saved=await api(`/projects/${id}/world`,{method:'PUT',body:JSON.stringify({baseRevision:state.world.revision,world})});
    if(state.project?.id===id)renderWorld(saved);
  }catch(error){$('#worldStatus').textContent=error.message}
};
function renderNodes(){$('#canvas').innerHTML=state.nodes.map((n,i)=>`<div class="node" data-i="${i}"><span class="index">${i+1}</span><div><b>${esc(n.id)}</b><small>${esc(n.solver || n.command)} · 依赖 ${esc(n.dependsOn.join(', ')||'无')}</small></div><button data-delete="${i}">删除</button></div>`).join('')||'<div class="empty">添加节点，构建 CAD → CAE → CAM → 检验 → 归档任务图</div>';document.querySelectorAll('.node').forEach(e=>e.onclick=ev=>{if(!ev.target.dataset.delete)editNode(+e.dataset.i)});document.querySelectorAll('[data-delete]').forEach(e=>e.onclick=ev=>{ev.stopPropagation();state.nodes.splice(+e.dataset.delete,1);renderNodes()})}
function editNode(i) {
  const node = state.nodes[i];
  $('#params').innerHTML = '<label for="pId">节点 ID</label><input id="pId"><label for="pCmd">求解器或命令</label><select id="pCmd"></select><label for="pAsset" id="pAssetLabel">世界资产</label><select id="pAsset"></select><div id="pObservations"></div><label for="pArgs">参数（每行一个）</label><textarea id="pArgs"></textarea><label for="pInputFrom" id="pInputLabel">复用节点输入</label><select id="pInputFrom"></select><label for="pScene" id="pSceneLabel">世界场景 JSON（选填）</label><textarea id="pScene" rows="10"></textarea><label for="pResultFrom" id="pResultLabel">跨域结果绑定 JSON（选填）</label><textarea id="pResultFrom" rows="6"></textarea><label for="pDeps">依赖（逗号分隔）</label><input id="pDeps"><button id="saveNode">保存</button>';
  const select = $('#pCmd');
  for (const solver of state.solvers.filter(s => s.available))
    select.add(new Option(solver.label || solverLabels[solver.id] || solver.id, 'solver/' + solver.id));
  for (const command of state.commands.filter(command => command !== 'physical-ai'))
    select.add(new Option(command, 'command/' + command));
  select.value = node.solver ? 'solver/' + node.solver : 'command/' + node.command;
  $('#pId').value = node.id;
  const previousOption = state.solvers.find(s => s.id === node.solver)?.jsonOption;
  const sceneIndex = previousOption ? node.args.indexOf(previousOption) : -1;
  $('#pScene').value = node.fieldProbe ? JSON.stringify(node.fieldProbe, null, 2) :
    (sceneIndex === -1 ? '' : node.args[sceneIndex + 1] || '');
  const savedResults = node.resultsFrom || node.resultFrom;
  $('#pResultFrom').value = savedResults ? JSON.stringify(savedResults, null, 2) : '';
  $('#pArgs').value = node.args.filter((_, index) => sceneIndex === -1 || ![sceneIndex, sceneIndex + 1].includes(index)).join('\n');
  const selectedSolver = () => state.solvers.find(s => select.value === 'solver/' + s.id);
  const binding = $('#pInputFrom');
  const asset = $('#pAsset');
  const observations = $('#pObservations');
  const worldAssets = document.createElement('div');
  observations.before(worldAssets);
  const showObservations = () => {
    const choices = state.world?.world?.observations || [];
    observations.replaceChildren();
    if (!asset.value || binding.value) return;
    for (const [parameter, rule] of Object.entries(selectedSolver()?.observationInputs || {})) {
      const available = choices.filter(item => item.assetId === asset.value &&
        item.quantity === rule.quantity && item.unit === rule.unit);
      if (!available.length) continue;
      const dropdown = document.createElement('select');
      dropdown.dataset.parameter = parameter;
      dropdown.append(new Option('使用作业输入', ''), ...available.map(item =>
        new Option(`${item.observedAt} · ${item.value} ${item.unit} · ${item.provenance.kind}`, item.id)));
      dropdown.value = node.observationsFrom?.[parameter] || '';
      const label = document.createElement('label');
      label.textContent = parameter;
      label.append(dropdown);
      observations.append(label);
    }
  };
  asset.onchange = showObservations;
  const syncScene = () => { $('#pScene').disabled = !!binding.value; showObservations(); };
  const showScene = () => {
    const solver = selectedSolver();
    const fieldProbe = solver?.id === 'field-probe';
    $('#pSceneLabel').hidden = $('#pScene').hidden = !solver?.jsonOption && !fieldProbe;
    $('#pSceneLabel').textContent = fieldProbe ? '场量查询 JSON（上游节点、场量、网格原点、资产 ID）' : solver?.jsonLabel || '';
    $('#pArgs').hidden = $('#params label[for="pArgs"]').hidden = fieldProbe;
    $('#pResultLabel').hidden = $('#pResultFrom').hidden = !Object.keys(solver?.resultAdapters || {}).length;
    $('#pResultLabel').textContent = Object.keys(solver?.resultInputFields || {}).length ?
      '跨域结果绑定 JSON（可填多条数组）' : '跨域结果绑定 JSON（选填）';
    const assets = (state.world?.world?.assets || []).filter(item => solver?.assetKinds?.includes(item.kind));
    const assetChoice = asset.value || node.assetId || '';
    asset.replaceChildren(new Option('不绑定具体资产', ''), ...assets.map(item => new Option(item.label, item.id)));
    asset.value = assets.some(item => item.id === assetChoice) ? assetChoice : '';
    $('#pAssetLabel').hidden = asset.hidden = !assets.length;
    const roles = Object.entries(solver?.worldAssetRoles || {});
    worldAssets.replaceChildren();
    for (const [role, rule] of roles) {
      const control = document.createElement('select');
      control.dataset.worldRole = role;
      const choices = (state.world?.world?.assets || []).filter(item => rule.kinds.includes(item.kind));
      control.append(new Option('选择世界资产', ''), ...choices.map(item => new Option(item.label, item.id)));
      control.value = choices.some(item => item.id === node.assetBindings?.[role]) ? node.assetBindings[role] : '';
      const label = document.createElement('label');
      label.textContent = rule.label || role;
      label.append(control);
      worldAssets.append(label);
    }
    const chosen = binding.value || node.inputFrom || '';
    const sources = !roles.length && solver?.inputSchema ? state.nodes.slice(0, i).filter(source => {
      const spec = state.solvers.find(s => s.id === source.solver);
      return spec?.inputSchema === solver.inputSchema && !(spec.worldAssetGroup && source.assetBindings) &&
        (source.inputFrom || source.args.includes(spec.jsonOption));
    }) : [];
    binding.replaceChildren(new Option('手动填写', ''), ...sources.map(source => new Option(source.id, source.id)));
    binding.value = sources.some(source => source.id === chosen) ? chosen : '';
    $('#pInputLabel').hidden = binding.hidden = !sources.length;
    syncScene();
  };
  binding.onchange = syncScene;
  select.onchange = showScene;
  showScene();
  $('#pDeps').value = node.dependsOn.join(',');
  $('#saveNode').onclick = () => {
    const [kind, selected] = select.value.split('/');
    const args = $('#pArgs').value.split('\n').filter(Boolean);
    const solver = selectedSolver();
    let fieldProbe;
    if (selected === 'field-probe') {
      try { fieldProbe = JSON.parse($('#pScene').value); }
      catch { alert('请输入有效的场量查询 JSON'); return; }
      if (!fieldProbe || !state.nodes.some(item => item !== node && item.id === fieldProbe.fromNode) ||
          typeof fieldProbe.field !== 'string' || typeof fieldProbe.meshOrigin !== 'string' ||
          !Array.isArray(fieldProbe.assetIds) || !fieldProbe.assetIds.length) {
        alert('请选择上游节点并填写场量、原点和资产 ID'); return;
      }
    }
    const option = solver?.jsonOption;
    const source = binding.value;
    const scene = option && !source ? $('#pScene').value.trim() : '';
    let assetBindings = Object.fromEntries([...worldAssets.querySelectorAll('select')]
      .map(control => [control.dataset.worldRole, control.value]));
    const boundIds = Object.values(assetBindings);
    if (boundIds.includes('') || new Set(boundIds).size !== boundIds.length) {
      alert('请为每个角色选择不同的世界资产'); return;
    }
    const resultText = $('#pResultFrom').hidden ? '' : $('#pResultFrom').value.trim();
    let resultFrom;
    let resultInputs = [];
    if (resultText) {
      try { resultFrom = JSON.parse(resultText); }
      catch { alert('跨域结果绑定 JSON 格式无效'); return; }
      resultInputs = Array.isArray(resultFrom) ? resultFrom : [resultFrom];
      if (source || !resultInputs.length || resultInputs.some(result =>
          !result || typeof result.node !== 'string' || result.node === node.id ||
          !state.nodes.some(item => item.id === result.node))) {
        alert('跨域结果绑定需选择另一个节点且使用独立的作业输入'); return;
      }
      if (Array.isArray(resultFrom)) {
        const fields = resultInputs.map(result => solver?.resultInputFields?.[result.adapter]);
        if (fields.some((field, index) => !field ||
            (fields.indexOf(field) !== index && !solver?.resultAppendFields?.includes(field)))) {
          alert('检查结果绑定字段是否支持多次输入'); return;
        }
      }
    }
    if (!scene && !source && solver?.jsonRequired) { alert('请输入作业 JSON'); return; }
    if (scene) {
      let payload;
      try { payload = JSON.parse(scene); }
      catch { alert('作业 JSON 格式无效'); return; }
      if (asset.value) {
        if (!payload || typeof payload !== 'object' || Array.isArray(payload)) { alert('作业 JSON 必须是对象'); return; }
        payload[solver.assetInputField] = asset.value;
        const boundSpecies = state.world?.world?.assets.find(item => item.id === asset.value)?.speciesId;
        if (boundSpecies && solver.assetSpeciesField && payload[solver.assetSpeciesField] === undefined)
          payload[solver.assetSpeciesField] = boundSpecies;
      }
      for (const [role, id] of Object.entries(assetBindings)) {
        const path = solver.worldAssetRoles[role].path;
        const target = path.slice(0, -1).reduce((value, key) => value?.[key], payload);
        if (!target || typeof target !== 'object' || Array.isArray(target)) {
          alert(`作业 JSON 缺少 ${path.slice(0, -1).join('.')} 对象`); return;
        }
        target[path.at(-1)] = id;
      }
      const entries = solver.worldAssetGroup ? Object.entries(payload?.[solver.worldAssetGroup] || {}) : [];
      if (entries.some(([, instance]) => Object.hasOwn(instance || {}, 'assetId'))) {
        const ids = new Set((state.world?.world?.assets || []).map(item => item.id));
        if (!entries.every(([, instance]) => ids.has(instance?.assetId))) {
          alert('请为每个模型实例填写当前世界版本中的资产 ID'); return;
        }
        assetBindings = Object.fromEntries(entries.map(([name, instance]) => [name, instance.assetId]));
      }
      args.push(option, asset.value || boundIds.length ? JSON.stringify(payload) : scene);
    }
    delete node.command;
    delete node.solver;
    node[kind] = selected;
    const oldId = node.id;
    node.id = $('#pId').value.trim();
    if (oldId !== node.id) {
      for (const other of state.nodes) {
        other.dependsOn = other.dependsOn.map(dep => dep === oldId ? node.id : dep);
        if (other.inputFrom === oldId) other.inputFrom = node.id;
        if (other.resultFrom?.node === oldId) other.resultFrom.node = node.id;
        for (const result of other.resultsFrom || []) if (result.node === oldId) result.node = node.id;
        if (other.fieldProbe?.fromNode === oldId) other.fieldProbe.fromNode = node.id;
      }
    }
    node.args = fieldProbe ? [] : args;
    if (asset.value) node.assetId = asset.value;
    else delete node.assetId;
    if (Object.keys(assetBindings).length) node.assetBindings = assetBindings;
    else delete node.assetBindings;
    const selectedObservations = [...observations.querySelectorAll('select')].filter(item => item.value);
    if (selectedObservations.length) node.observationsFrom = Object.fromEntries(
      selectedObservations.map(item => [item.dataset.parameter, item.value]));
    else delete node.observationsFrom;
    node.dependsOn = $('#pDeps').value.split(',').map(x => x.trim()).filter(Boolean);
    if (fieldProbe) {
      node.fieldProbe = fieldProbe;
      if (!node.dependsOn.includes(fieldProbe.fromNode)) node.dependsOn.push(fieldProbe.fromNode);
    } else delete node.fieldProbe;
    delete node.resultFrom;
    delete node.resultsFrom;
    if (Array.isArray(resultFrom)) node.resultsFrom = resultFrom;
    else if (resultFrom) node.resultFrom = resultFrom;
    for (const result of resultInputs) if (!node.dependsOn.includes(result.node)) node.dependsOn.push(result.node);
    if (source) {
      node.inputFrom = source;
      if (!node.dependsOn.includes(source)) node.dependsOn.push(source);
    } else {
      delete node.inputFrom;
    }
    renderNodes();
  };
}
function renderJobs(){$('#jobs').innerHTML=state.jobs.map(j=>`<div class="job"><header><b>${esc(j.name)}</b><span class="state-${j.state}">${j.state}</span></header><small>${j.id} · ${new Date(j.createdAt*1000).toLocaleString()}</small><div class="progress"><i style="width:${j.progress}%"></i></div><div>${j.nodes.map(n=>`${esc(n.id)}: <span class="state-${n.state}">${n.state}</span>`).join(' · ')}</div>${!['succeeded','failed','cancelled','blocked'].includes(j.state)?`<button data-cancel="${j.id}">取消</button>`:''}${['failed','cancelled','blocked'].includes(j.state)?`<button data-retry="${j.id}">重试</button>`:''}</div>`).join('')||'<div class="empty">暂无任务</div>';document.querySelectorAll('[data-cancel]').forEach(e=>e.onclick=()=>api(`/jobs/${e.dataset.cancel}/cancel`,{method:'POST'}));document.querySelectorAll('[data-retry]').forEach(e=>e.onclick=()=>api(`/jobs/${e.dataset.retry}/retry`,{method:'POST'}))}
const solverLabels = {
  nonlinear: '有限变形与材料塑性', contact: '接触与摩擦', 'structural-dynamics': '结构动力',
  fatigue: '疲劳寿命', fracture: '相场断裂', multiphysics: '热弹耦合',
  'field-probe': '世界资产场量查询',
  'thermal-load': '铸件温度载荷与热应力',
  'fluid-structure': '流固耦合', 'casting-optimization': '分支浇道优化',
};
function renderSolvers() {
  const rows = state.solvers.map(solver => {
    const row = document.createElement('div');
    row.className = 'solver ' + (solver.available ? 'ready' : 'required');
    const name = document.createElement('button');
    name.textContent = solver.label || solverLabels[solver.id] || solver.id;
    name.disabled = !solver.available;
    name.title = '添加工作流节点';
    name.onclick = () => {
      $('#addNode').click();
      const node = state.nodes.at(-1);
      node.solver = solver.id;
      delete node.command;
      if (solver.command === 'physical-ai' || solver.id === 'field-probe') {
        node.args = [];
      } else if (solverLabels[solver.id]) {
        node.args = [solver.command === 'advanced-cae' ? 'input.case' : 'input.json', 'artifacts/' + node.id];
      }
      renderNodes();
      editNode(state.nodes.length - 1);
    };
    const metadata = document.createElement('small');
    metadata.textContent = (solver.available ? solver.command : (solver.reason || '当前构建未启用')) + ' · ' + solver.maturity;
    row.append(name, metadata);
    return row;
  });
  $('#solvers').replaceChildren(...rows);
}
function renderResults() {
  for (const select of [$('#leftResult'), $('#rightResult')]) {
    const previous = select.value;
    select.replaceChildren(...state.jobs.map(job => new Option(`${job.name} · ${job.state}`, job.id)));
    if (state.jobs.some(job => job.id === previous)) select.value = previous;
  }
  compare();
}
function compare() {
  const [left, right] = [$('#leftResult'), $('#rightResult')]
    .map(select => state.jobs.find(job => job.id === select.value));
  const summary = job => ({state: job.state,
    nodes: job.nodes.map(({id, state, exitCode}) => ({id, state, exitCode}))});
  if (left && right) $('#comparison').textContent = JSON.stringify({left: summary(left), right: summary(right)}, null, 2);
  renderStudies([...new Set([left, right].filter(Boolean))]);
}
function renderStudies(jobs) {
  const panel = $('#studies');
  panel.replaceChildren();
  const labels = {energyKWh: '电耗', deliveredM3: '供水量', finalTankLevelM: '最终水位',
    finalPondOxygenMgL: '最终溶氧', minimumPondOxygenMgL: '最低溶氧'};
  const engineeringFiles = {
    'coastal-wave': [['近岸波浪断面 CSV', 'coastal-wave.csv'], ['浅化与破碎摘要 JSON', 'coastal-wave-summary.json']],
    'port-tide': [['港口潮位 CSV', 'port-water-level.csv'], ['潮位基准与时序 JSON', 'port-water-level.json']],
    'shore-power': [['逐船岸电与船载用电 CSV', 'shore-power-timeline.csv'], ['岸电能量摘要 JSON', 'shore-power-summary.json']],
    'quay-crane': [['岸桥逐动作机械与电力 CSV', 'quay-crane-timeline.csv'], ['岸桥装卸与能量 JSON', 'quay-crane-summary.json'],
      ['已落地货物放行 JSON', 'quay-crane-cargo.json']],
    'operations': [['工序队列及等待 CSV', 'operations-jobs.csv']],
    'aquacrop': [['作物水量通量 CSV', 'crop-water-flux.csv'], ['作物收获 JSON', 'crop-harvest.json']],
    'wind-power': [['风机功率与停机时序 CSV', 'wind-power-timeline.csv'], ['风电可发电量 JSON', 'wind-power-generation.json']],
    'hydraulic-network': [['EPANET 节点时序 CSV', 'hydraulic-node-state.csv'], ['管网到田水量 JSON', 'hydraulic-delivery.json']],
    'solar-pv': [['光伏逐时段功率 CSV', 'solar-pv-timeline.csv'], ['光伏可发电量 JSON', 'solar-pv-generation.json']],
    'weather-grid': [['气象站点时序 JSON', 'site-weather.json']],
    'food-thermal': [['食品加热与冷却时序 CSV', 'food-thermal-timeline.csv'], ['批次末端温度场 CSV', 'food-thermal-field.csv'],
      ['食品热工摘要 JSON', 'food-thermal-summary.json']],
    'terrain-dem': [['投影高程窗口 JSON', 'dem-grid.json']],
    'surface-flood': [['二维地表最大与末端水深 CSV', 'surface-flood-grid.csv'], ['地表水量摘要 JSON', 'surface-flood-summary.json'],
      ['地表逐时段水量 CSV', 'surface-flood-water-budget.csv']],
    'stormwater': [['检查井积水时序 CSV', 'stormwater-junctions.csv'], ['管道有向流量 CSV', 'stormwater-pipe-flows.csv'],
      ['雨洪摘要 JSON', 'stormwater-summary.json'], ['SWMM 原生报告', 'stormwater.rpt']],
    'barn-climate': [['畜舍热湿与通风 CSV', 'barn-climate.csv'], ['畜舍气候摘要 JSON', 'barn-climate-summary.json']],
    'mushroom-room': [['菌房热湿与通风 CSV', 'mushroom-room.csv'],
      ['菌房环境摘要 JSON', 'mushroom-room-summary.json'], ['风机用电时序 JSON', 'mushroom-room-ventilation-load.json']],
    'tank-loop': [['水箱水量时序 CSV', 'tank-state.csv'], ['水箱末态 JSON', 'tank-checkpoint.json']],
    'mineral-processing': [['磨矿分级粒径与质量平衡 CSV', 'mineral-size-balance.csv'],
      ['磨矿产量与用电时段 CSV', 'mineral-process-timeline.csv'], ['选矿回执 JSON', 'mineral-process-summary.json']],
    'milling-energy': [['机床用电时段 CSV', 'milling-power-profile.csv'], ['机床用电摘要 JSON', 'milling-energy-summary.json'],
      ['机床配电负载 JSON', 'milling-electrical-load.json']],
    'cold-storage': [['冷库和货物温度 CSV', 'cold-storage-state.csv'], ['冷链能量摘要 JSON', 'cold-storage-summary.json']],
    'textile-drying': [['干燥温湿度 CSV', 'drying-state.csv'], ['干燥批次摘要 JSON', 'drying-summary.json']],
    'mujoco-garment': [['裁片拓扑 JSON', 'garment-rest-mesh.json'], ['服装时序 JSONL', 'garment-state.jsonl'],
      ['三维末态 OBJ', 'garment-final.obj'], ['缝线与接触摘要 JSON', 'garment-summary.json']],
    'garment-inspection': [['样衣判定 JSON', 'garment-inspection.json'], ['逐项质检 CSV', 'garment-inspection.csv']],
    'garment-revision': [['版型迭代报告 JSON', 'garment-revision.json'], ['两版质检差异 CSV', 'garment-revision.csv']],
    'myohub-elbow': [['关节角度与力矩 CSV', 'elbow-joint.csv'], ['六肌肉状态 JSONL', 'elbow-state.jsonl'],
      ['肌骨求解摘要 JSON', 'elbow-summary.json'], ['固定版本模型来源 JSON', 'elbow-model-source.json']],
    'myohub-elbow-inverse': [['逆动力学力矩 CSV', 'elbow-inverse-joint.csv'],
      ['逐帧回代与肌肉分量 JSONL', 'elbow-inverse-state.jsonl'], ['逆求解摘要 JSON', 'elbow-inverse-summary.json'],
      ['固定版本模型来源 JSON', 'elbow-model-source.json']],
    'soft-indentation': [['力–位移 CSV', 'indentation-curve.csv'], ['压入求解摘要 JSON', 'indentation-summary.json'],
      ['参考四面体网格 JSON', 'indentation-mesh.json'], ['位移与接触场 JSONL', 'indentation-field.jsonl'],
      ['MuJoCo 模型 XML', 'indentation-model.xml']],
    'digital-input': [['数字采样波形 CSV', 'digital-waveform.csv'], ['数字响应摘要 JSON', 'digital-summary.json']],
    'circuit-transient': [['电路波形 CSV', 'circuit-waveforms.csv'], ['仿真摘要 JSON', 'circuit-summary.json'],
      ['生成的 SPICE 网表', 'circuit-generated.cir']],
    'borehole-geology': [['钻孔地层界面 CSV', 'geology-contacts.csv'], ['地层网格 JSON', 'geology-grid.json']],
    'groundwater': [['地下水压力与渗流 CSV', 'groundwater-field.csv'], ['水量预算 CSV', 'groundwater-budget.csv'],
      ['渗流摘要 JSON', 'groundwater-summary.json']],
    'heat-exchanger': [['换热温度与焓值 CSV', 'exchanger-profile.csv'], ['换热器摘要 JSON', 'exchanger-summary.json']],
    'ev-charging': [['站点功率 CSV', 'charging-power.csv'], ['充电会话 JSON', 'charging-summary.json'],
      ['站点电力负载 JSON', 'charging-electrical-load.json']],
    'vehicle-energy': [['驾驶循环 CSV', 'vehicle-drive-cycle.csv'], ['逐秒车辆电耗 CSV', 'vehicle-energy.csv'],
      ['车辆能耗摘要 JSON', 'vehicle-energy.json']],
    'satellite-orbit': [['TEME 轨道 CSV', 'orbit-track.csv'], ['WGS84 地面轨迹 GeoJSON', 'orbit-ground-track.geojson'],
      ['地面可见窗口 JSON', 'orbit-visibility.json']],
    'spacecraft-thermal': [['在轨温度与热量收支 CSV', 'spacecraft-thermal.csv'], ['在轨热响应摘要 JSON', 'spacecraft-thermal-summary.json']],
    'battery': [['电池状态时序 CSV', 'battery-state.csv'], ['供电结果 JSON', 'battery-supply.json']],
    'building-thermal': [['逐时热负荷 CSV', 'building-hourly-loads.csv'], ['IFC 热区映射 JSON', 'building-ifc-mapping.json'],
      ['EnergyPlus 模型', 'building.epJSON'], ['热负荷摘要 JSON', 'building-loads.json']],
    'power-grid': [['母线平衡 CSV', 'grid-hourly-buses.csv'], ['馈线功率 CSV', 'grid-hourly-lines.csv'],
      ['储能荷电 CSV', 'grid-hourly-storage.csv'], ['电源调度 CSV', 'grid-hourly-generators.csv'], ['配电摘要 JSON', 'grid-summary.json']],
  };
  const number = new Intl.NumberFormat(undefined, {maximumSignificantDigits: 6});
  for (const job of jobs) for (const node of job.nodes) {
    if (['arrivals-to-operations', 'voyage-to-berth'].includes(node.resultBinding?.adapter) && node.resultArtifact) {
      const transfer = node.resultBinding.transfer;
      const formatter = new Intl.NumberFormat(undefined, {maximumFractionDigits: 3});
      const kg = grams => formatter.format(grams / 1000) + ' kg';
      const arrival = node.resultBinding.adapter === 'voyage-to-berth' ? '到港' : '到站';
      renderArrivalResult(panel, job, node,
        `计划 ${kg(transfer.plannedCargoMassGrams)} · 进入工序 ${kg(transfer.releasedCargoMassGrams)} · ` +
        `窗口后${arrival} ${kg(transfer.arrivedAfterHorizonMassGrams)} · 无确认${arrival} ${kg(transfer.unconfirmedArrivalMassGrams)}`,
        `货运${arrival}清单 JSON`);
    }
    if (node.resultBinding?.adapter === 'rescue-to-operations' && node.resultArtifact) {
      const transfer = node.resultBinding.transfer;
      const statuses = transfer.responseStatuses;
      renderArrivalResult(panel, job, node,
        `计划响应 ${transfer.plannedResponses} · 已到场 ${statuses.arrived} · 进入现场工序 ${transfer.releasedRescueJobs} · ` +
        `窗口后到场 ${transfer.arrivedAfterHorizon} · 在途 ${statuses['in-progress']} · ` +
        `未出发 ${statuses['not-departed']} · 中途移除 ${statuses.removed}`,
        '车辆响应与到场 JSON');
    }
    if (node.resultBinding?.adapter === 'station-service-to-cold-storage' && node.resultArtifact) {
      const row = document.createElement('p');
      const transfer = node.resultBinding.transfer;
      row.textContent = `${job.name} · 入库 ${transfer.loadedMassGrams / 1000} kg · 待卸 ${transfer.unfinishedMassGrams / 1000} kg · 开门 ${transfer.doorOpenMs / 1000} s`;
      panel.append(row);
    }
    const textile = (node.resultBindings || [node.resultBinding]).filter(
      binding => binding?.adapter === 'textile-batch-to-finishing');
    if (textile.length && node.resultArtifact) renderTextileResult(panel, job, node, textile);
    const drainageTraffic = node.resultBinding?.adapter === 'stormwater-to-road-speed';
    const resultKind = node.solver === 'geodesic-coastal-wave' ? 'coastal-wave' : node.solver;
    const outputs = drainageTraffic ? [['车辆时序 JSONL', 'traffic-state.jsonl']] : engineeringFiles[resultKind];
    if (Array.isArray(outputs) && node.state === 'succeeded' && node.resultArtifact) {
      const section = document.createElement('article');
      section.className = 'job';
      const heading = document.createElement('strong');
      heading.textContent = `${job.name} · ${node.asset?.id ?? node.id}`;
      if (node.resultBinding?.adapter === 'grid-supply-to-charging') heading.textContent += ' · 配电限额重放';
      if (node.resultBinding?.adapter === 'grid-supply-to-cold-storage') heading.textContent += ' · 限供温度重放';
      if (node.resultBinding?.adapter === 'grid-supply-to-food-thermal') heading.textContent += ' · 食品加热槽限供重放';
      if (node.resultBinding?.adapter === 'food-thermal-to-cold-storage') heading.textContent += ' · 热工批次入库';
      if (node.resultBinding?.adapter === 'cold-cargo-to-storage') heading.textContent += ' · 冷藏到货入库';
      if (node.resultBinding?.adapter === 'battery-supply-to-cold-storage') heading.textContent += ' · 冷藏箱电池欠压回放';
      const route = (node.resultBindings ?? [node.resultBinding]).find(binding => binding?.adapter === 'route-to-cold-storage');
      if (route) heading.textContent += ' · SUMO 冷链运输';
      if (node.resultBindings?.some(binding => binding.adapter === 'road-weather-to-cold-storage')) {
        heading.textContent += ' · 路段逐时气象';
      }
      if (node.resultBinding?.adapter === 'grid-supply-to-milling') heading.textContent += ' · 机床限供重放';
      if (node.resultBinding?.adapter === 'grid-supply-to-mineral') heading.textContent += ' · 选矿限供重放';
      if (node.resultBinding?.adapter === 'grid-supply-to-barn') heading.textContent += ' · 畜舍限供重放';
      if (node.resultBinding?.adapter === 'grid-supply-to-mushroom-room') heading.textContent += ' · 菌房限供重放';
      if (node.resultBinding?.adapter === 'mushroom-room-state-resume') heading.textContent += ' · 菌房状态续算';
      if (node.resultBinding?.adapter === 'mushroom-condensate-to-tank') {
        const amount = node.resultBinding.transfer.capturedM3 * 1000;
        heading.textContent += ` · 凝水入箱 ${number.format(amount)} L`;
      }
      if (node.solver === 'mushroom-room' && (node.resultBindings || [node.resultBinding]).some(
          binding => binding?.adapter === 'site-weather-to-mushroom-room')) heading.textContent += ' · 区域气象驱动';
      if (node.resultBinding?.adapter === 'grid-supply-to-surface-pumps') heading.textContent += ' · 排涝泵限供重放';
      if (node.resultBinding?.adapter === 'grid-supply-to-stormwater-pumps') heading.textContent += ' · 管网排涝限供重放';
      if (node.resultBinding?.adapter === 'grid-supply-to-hydraulic') heading.textContent += ' · 供水泵组限供重放';
      if (node.resultBinding?.adapter === 'grid-supply-to-shore-power') heading.textContent += ' · 岸电限供重放';
      if (node.resultBinding?.adapter === 'grid-supply-to-quay-crane') heading.textContent += ' · 岸桥限供重放';
      const files = document.createElement('p');
      const directory = node.resultArtifact.split('/').slice(0, -1).map(encodeURIComponent).join('/');
      const root = `/projects/${encodeURIComponent(job.projectId)}/${directory}/`;
      const addFile = ([label, name]) => {
        const link = document.createElement('a');
        link.textContent = label;
        link.href = '/api/v1' + root + name;
        if (files.childNodes.length) files.append(' · ');
        files.append(link);
      };
      outputs.forEach(addFile);
      if (node.resultBinding?.adapter === 'tide-to-coastal-wave')
        addFile(['逐时破碎位置与能流 JSON', 'coastal-wave-tide.json']);
      if (node.solver === 'spacecraft-thermal') {
        api(root + 'spacecraft-thermal-summary.json').then(report => {
          const row = document.createElement('p');
          row.textContent = `温度 ${number.format(report.minimumTemperatureK)}–${number.format(report.maximumTemperatureK)} K · ` +
            `太阳吸热 ${number.format(report.absorbedSolarJ / 1000)} kJ · ` +
            `热量残差 ${number.format(report.maximumHeatBalanceResidualJ)} J`;
          if (report.thermostat) {
            row.textContent += ` · 加热器 ${report.thermostat.eventCount} 次切换 · ${number.format(report.thermostat.heaterWh)} Wh`;
            addFile(['恒温开关事件 JSON', 'spacecraft-thermostat-events.json']);
            if (!report.powerCutoff) addFile(['加热负载 JSON', 'spacecraft-heater-load.json']);
            if (report.powerCutoff) row.textContent += ` · 供电时长 ${number.format(report.powerCutoff.suppliedUntilSeconds)} s · ` +
              `加热欠供 ${number.format(report.thermostat.unservedHeaterWh)} Wh`;
          }
          section.append(row);
        }).catch(() => {});
      }
      if (node.solver === 'satellite-orbit') {
        api(root + 'result.json').then(receipt => {
          const sun = receipt.metrics?.illumination;
          if (!sun || !receipt.sha256?.['orbit-illumination.csv'] || !receipt.sha256?.['orbit-illumination.json']) return;
          addFile(['日照与阵列功率 CSV', 'orbit-illumination.csv']);
          addFile(['地影窗口 JSON', 'orbit-illumination.json']);
          if (receipt.sha256?.['orbit-array-power.json']) addFile(['阵列功率时序 JSON', 'orbit-array-power.json']);
          if (receipt.sha256?.['orbit-irradiance.json']) addFile(['在轨辐照度时序 JSON', 'orbit-irradiance.json']);
          const row = document.createElement('p');
          row.textContent = `地影遮挡 ${number.format(sun.occultationSeconds / 60)} min · ` +
            `本影 ${number.format(sun.umbraSeconds / 60)} min`;
          if (sun.array) row.textContent += ` · 阵列可用电量 ${number.format(sun.array.availableWh)} Wh`;
          section.append(row);
        }).catch(() => {});
      }
      if (node.resultBinding?.adapter === 'orbit-array-to-battery') {
        const transfer = node.resultBinding.transfer;
        const row = document.createElement('p');
        row.textContent = `阵列送入母线 ${number.format(transfer.arrayOnBusWh)} Wh · ` +
          `在轨负载 ${number.format(transfer.loadWh)} Wh · ${transfer.periodCount} 个功率时段`;
        section.append(row);
      }
      if (node.resultBinding?.adapter === 'spacecraft-heater-to-battery') {
        const transfer = node.resultBinding.transfer;
        const row = document.createElement('p');
        row.textContent = `加热负载 ${number.format(transfer.heaterWh)} Wh · ` +
          `电池端需求 ${number.format(transfer.batteryDemandWh)} Wh`;
        section.append(row);
      }
      if (node.resultBinding?.adapter === 'battery-selection-to-battery') {
        const transfer = node.resultBinding.transfer;
        const row = document.createElement('p');
        row.textContent = `选型复算 · ${transfer.seriesCells} 串 ${transfer.parallelCells} 并 · ` +
          `端电压下限 ${number.format(transfer.minimumPackVoltageV)} V`;
        section.append(row);
      }
      const sharedArray = node.resultBindings?.find(binding => binding.adapter === 'orbit-array-to-shared-bus');
      if (sharedArray) {
        const transfer = sharedArray.transfer;
        const row = document.createElement('p');
        row.textContent = `共用母线 · 阵列输入 ${number.format(transfer.arrayOnBusWh)} Wh · ` +
          `加热 ${number.format(transfer.heaterWh)} Wh · ${transfer.periodCount} 个功率时段`;
        section.append(row);
      }
      if (node.solver === 'mushroom-room') {
        api(root + 'result.json').then(receipt => {
          if (receipt.sha256?.['mushroom-room-state.json']) addFile(['菌房末态检查点 JSON', 'mushroom-room-state.json']);
          if (receipt.sha256?.['mushroom-room-condensate.json']) addFile(['菌房凝水量 JSON', 'mushroom-room-condensate.json']);
        }).catch(() => {});
        api(root + 'mushroom-room-summary.json').then(room => {
          const row = document.createElement('p');
          row.textContent = `末态 ${number.format(room.finalTemperatureC)} °C · ` +
            `相对湿度 ${number.format(room.finalRelativeHumidity * 100)}% · ` +
            `CO₂ ${number.format(room.finalCO2Ppm)} ppm · 凝水 ${number.format(room.condensedKg)} kg · ` +
            `风机 ${number.format(room.ventilationEnergyWh)} Wh`;
          if (room.gridSupply)
            row.textContent += ` · 获配 ${number.format(room.gridSupply.allocatedWh)} Wh · ` +
              `限供 ${number.format(room.gridSupply.curtailedSeconds / 60)} min`;
          if (room.nextStartAt) row.textContent += ` · 续算起点 ${room.nextStartAt}`;
          section.append(row);
        }).catch(() => {});
      }
      if (node.solver === 'soft-indentation') showIndentationCurve(section, root, number);
      if (node.solver === 'garment-inspection') {
        api(root + 'garment-inspection.json').then(inspection => renderGarmentInspection(section, inspection))
          .catch(() => {});
      }
      if (node.solver === 'myohub-elbow') {
        api(root + 'result.json').then(receipt => {
          if (receipt.sha256?.['elbow-kinematics.json']) addFile(['可复算的正向轨迹 JSON', 'elbow-kinematics.json']);
        }).catch(() => {});
        api(root + 'elbow-summary.json').then(elbow => {
          const row = document.createElement('p');
          row.textContent = `${elbow.muscleNames.length} 个肌肉 · ${number.format(elbow.stopSeconds)} s · ` +
            `采样角度 ${number.format(elbow.minimumSampledAngleRad)}–${number.format(elbow.maximumSampledAngleRad)} rad · ` +
            `肌肉力矩峰值 ${number.format(elbow.peakSampledMuscleTorqueNm)} N·m`;
          section.append(row);
        }).catch(() => {});
      }
      if (node.solver === 'myohub-elbow-inverse') {
        api(root + 'elbow-inverse-summary.json').then(elbow => {
          const row = document.createElement('p');
          row.textContent = `${elbow.sampleCount} 帧 · 所需净力矩峰值 ${number.format(elbow.peakAbsoluteRequiredJointTorqueNm)} N·m · ` +
            `正向回代最大误差 ${number.format(elbow.maximumAccelerationReplayErrorRadS2)} rad/s²`;
          if (elbow.motionMode === 'forward-replay')
            row.textContent += ` · 外力矩复算最大差值 ${number.format(elbow.maximumExternalTorqueDifferenceNm)} N·m`;
          section.append(row);
        }).catch(() => {});
        if (node.resultBinding?.adapter === 'elbow-forward-to-inverse') {
          const link = document.createElement('a');
          link.textContent = '本次复算的正向轨迹';
          link.href = `/api/v1/projects/${encodeURIComponent(job.projectId)}/${node.resultBinding.path.split('/').map(encodeURIComponent).join('/')}`;
          files.append(' · ', link);
        }
      }
      if (node.solver === 'garment-revision') {
        for (const binding of node.resultBindings || []) {
          const link = document.createElement('a');
          link.textContent = binding.inputField === 'baseline' ? '基准版质检依据' : '候选版质检依据';
          link.href = `/api/v1/projects/${encodeURIComponent(job.projectId)}/${binding.path.split('/').map(encodeURIComponent).join('/')}`;
          files.append(' · ', link);
        }
        api(root + 'garment-revision.json').then(result => {
          const row = document.createElement('p');
          const label = value => value === 'pass' ? '合格' : '不合格';
          const count = result.transitions;
          row.textContent = `${result.baselineRevision} ${label(result.baselineVerdict)} → ` +
            `${result.candidateRevision} ${label(result.candidateVerdict)} · ` +
            `已解决 ${count.resolved} · 新增问题 ${count.regressed} · 仍有问题 ${count.persistent} · ` +
            `新增检查 ${count.added} · 移除检查 ${count.removed}`;
          section.append(row);
        }).catch(() => {});
      }
      if (node.solver === 'mujoco-garment') {
        api(root + 'result.json').then(receipt => {
          if (!receipt.sha256?.['garment-strain.json']) return;
          addFile(['裁片应变场 JSON', 'garment-strain.json']);
          showGarmentStrain(section, root);
        }).catch(() => {});
      }
      if (node.solver === 'aquacrop') {
        api(root + 'result.json').then(receipt => {
          if (receipt.sha256?.['crop-chloride-timeline.csv']) addFile(['土壤氯离子逐日质量账 CSV', 'crop-chloride-timeline.csv']);
          if (receipt.sha256?.['crop-chloride.json']) addFile(['土壤留存与渗漏氯离子 JSON', 'crop-chloride.json']);
        }).catch(() => {});
      }
      if (node.solver === 'hydraulic-network') {
        api(root + 'result.json').then(receipt => {
          if (receipt.sha256?.['hydraulic-pump-reservation.json']) addFile(['泵组预留功率 JSON', 'hydraulic-pump-reservation.json']);
          if (receipt.sha256?.['hydraulic-grid-replay.json']) addFile(['泵组用电与启停 JSON', 'hydraulic-grid-replay.json']);
          if (receipt.sha256?.['hydraulic-pumps.csv']) addFile(['水泵流量、扬程与功率 CSV', 'hydraulic-pumps.csv']);
          if (receipt.sha256?.['hydraulic-chloride-timeline.csv']) addFile(['出口与水箱氯离子时序 CSV', 'hydraulic-chloride-timeline.csv']);
          if (receipt.sha256?.['hydraulic-chloride.json']) addFile(['到田氯离子质量与浓度 JSON', 'hydraulic-chloride.json']);
        }).catch(() => {});
      }
      if (node.solver === 'operations') {
        api(root + 'result.json').then(receipt => {
          if (receipt.sha256?.['operations-tide-admission.json']) {
            const joint = node.resultBindings?.some(binding => binding.adapter === 'coastal-wave-to-berth');
            addFile([joint ? '潮位与波况联合准入 JSON' : '吃水、等潮与靠泊事件 JSON', 'operations-tide-admission.json']);
          }
        }).catch(() => {});
      }
      if (node.solver === 'food-thermal') {
        api(root + 'result.json').then(receipt => {
          if (receipt.sha256?.['food-thermal-load.json']) addFile(['食品批次实际用电 JSON', 'food-thermal-load.json']);
          if (receipt.sha256?.['food-thermal-reservation.json']) addFile(['食品加热槽预留功率 JSON', 'food-thermal-reservation.json']);
        }).catch(() => {});
      }
      if (node.solver === 'stormwater') {
        api(root + 'result.json').then(receipt => {
          if (receipt.sha256?.['coupled-exchange.csv']) {
            addFile(['管网与地表交换账本 CSV', 'coupled-exchange.csv']);
            addFile(['双向联算地表水深 CSV', 'coupled-surface-grid.csv']);
          }
          if (receipt.sha256?.['coupled-surface-budget.csv']) addFile(['双向联算地表水量 CSV', 'coupled-surface-budget.csv']);
          if (receipt.sha256?.['surface-flood-map.geojson']) addFile(['双向联算地表积水 GeoJSON', 'surface-flood-map.geojson']);
          if (receipt.sha256?.['surface-pump-timeline.csv']) addFile(['联算排涝泵抽水与用电 CSV', 'surface-pump-timeline.csv']);
        }).catch(() => {});
      }
      if (node.solver === 'surface-flood') {
        api(root + 'result.json').then(receipt => {
          if (receipt.sha256?.['surface-flood-map.geojson']) addFile(['地表积水地图 GeoJSON', 'surface-flood-map.geojson']);
          if (receipt.sha256?.['surface-pump-timeline.csv']) addFile(['排涝泵抽水与用电 CSV', 'surface-pump-timeline.csv']);
        }).catch(() => {});
      }
      if (drainageTraffic && node.resultBinding.transfer.roads.some(road => road.windows)) {
        addFile(['SUMO 积水限速配置 XML', 'road-speed-control.add.xml']);
      }
      if (node.solver === 'barn-climate') {
        api(root + 'result.json').then(receipt => {
          if (receipt.sha256?.['barn-ventilation-load.json']) addFile(['畜舍风机负载 JSON', 'barn-ventilation-load.json']);
        }).catch(() => {});
      }
      if (node.solver === 'mineral-processing') {
        api(root + 'result.json').then(receipt => {
          if (receipt.sha256?.['mineral-water-balance.csv']) addFile(['选矿水量平衡 CSV', 'mineral-water-balance.csv']);
        }).catch(() => {});
      }
      if (node.resultBinding?.adapter === 'grid-supply-to-milling') {
        addFile(['机床续作位置 JSON', 'milling-dispatch.json']);
        addFile(['机床运动与等待 CSV', 'milling-dispatch-moves.csv']);
      } else if (node.solver === 'milling-energy') {
        api(root + 'result.json').then(receipt => {
          if (receipt.sha256?.['milling-power-reservation.json']) {
            addFile(['机床配电功率预留 JSON', 'milling-power-reservation.json']);
          }
        }).catch(() => {});
      }
      if (node.solver === 'power-grid' &&
          ['milling-machine', 'milling-reservation'].includes(node.resultBinding?.transfer?.sourceKind)) {
        addFile(['机床需求与可供功率 JSON', 'grid-milling-supply.json']);
      }
      if (node.solver === 'power-grid' && node.resultBinding?.transfer?.sourceKind === 'mineral-processing') {
        addFile(['选矿线需求与可供功率 JSON', 'grid-mineral-supply.json']);
      }
      if (node.solver === 'power-grid' && node.resultBinding?.transfer?.sourceKind === 'barn-ventilation') {
        addFile(['畜舍风机需求与可供功率 JSON', 'grid-barn-supply.json']);
      }
      if (node.solver === 'power-grid' && node.resultBinding?.transfer?.sourceKind === 'surface-pump-reservation') {
        addFile(['排涝泵需求与可供功率 JSON', 'grid-surface-pump-supply.json']);
      }
      if (node.solver === 'power-grid' && node.resultBinding?.transfer?.sourceKind === 'stormwater-pump-reservation') {
        addFile(['联算排涝泵需求与可供功率 JSON', 'grid-stormwater-pump-supply.json']);
      }
      if (node.solver === 'cold-storage') {
        api(root + 'result.json').then(receipt => {
          if (receipt.sha256?.['cold-storage-battery-load.json']) addFile(['冷藏箱电池功率序列 JSON', 'cold-storage-battery-load.json']);
          if (receipt.sha256?.['cold-storage-power-profile.csv']) {
            addFile(['制冷用电时段 CSV', 'cold-storage-power-profile.csv']);
            addFile(['冷库配电负载 JSON', 'cold-storage-electrical-load.json']);
          }
        }).catch(() => {});
      }
      if (node.solver === 'textile-drying') {
        api(root + 'result.json').then(receipt => {
          if (receipt.sha256?.['drying-batch.json']) addFile(['干燥批次放行凭证 JSON', 'drying-batch.json']);
        }).catch(() => {});
      }
      if (node.solver === 'circuit-transient') {
        api(root + 'result.json').then(receipt => {
          if (receipt.sha256?.['circuit-thresholds.json']) addFile(['模拟阈值事件 JSON', 'circuit-thresholds.json']);
        }).catch(() => {});
      }
      if (node.solver === 'groundwater') {
        api(root + 'result.json').then(receipt => {
          if (receipt.sha256?.['groundwater-electrical-load.json']) addFile(['抽排井电力负载 JSON', 'groundwater-electrical-load.json']);
          if (receipt.sha256?.['groundwater-chloride-field.csv']) addFile(['含水层氯离子末端场 CSV', 'groundwater-chloride-field.csv']);
          if (receipt.sha256?.['groundwater-chloride-budget.csv']) addFile(['地下水每日氯离子收支 CSV', 'groundwater-chloride-budget.csv']);
          if (receipt.sha256?.['groundwater-chloride.json']) addFile(['地下水溶质质量账 JSON', 'groundwater-chloride.json']);
          if (receipt.sha256?.['groundwater-water-daily.csv']) addFile(['地下水每日补排与蓄水 CSV', 'groundwater-water-daily.csv']);
          if (receipt.sha256?.['groundwater-observations.csv']) addFile(['观测井水头与浓度时序 CSV', 'groundwater-observations.csv']);
        }).catch(() => {});
      }
      if (node.solver === 'building-thermal') {
        api(root + 'result.json').then(receipt => {
          if (receipt.sha256?.['building-hourly-windows.csv']) addFile(['逐窗热量与太阳得热 CSV', 'building-hourly-windows.csv']);
          if (receipt.sha256?.['building-hourly-operations.csv']) addFile(['逐时使用与通风 CSV', 'building-hourly-operations.csv']);
          if (receipt.sha256?.['building-hourly-heat-pump.csv']) addFile(['逐时热泵与耗电 CSV', 'building-hourly-heat-pump.csv']);
          if (receipt.sha256?.['building-electrical-load.json']) addFile(['供电时窗 JSON', 'building-electrical-load.json']);
        }).catch(() => {});
      }
      if (node.solver === 'power-grid') {
        api(root + 'result.json').then(receipt => {
          if (receipt.sha256?.['grid-ac-buses.csv']) {
            [['交流电压 CSV', 'grid-ac-buses.csv'], ['交流线路与损耗 CSV', 'grid-ac-lines.csv'],
              ['平衡电源 CSV', 'grid-ac-slack.csv']].forEach(addFile);
          }
          if (receipt.sha256?.['grid-charging-supply.json']) addFile(['充电可供功率 JSON', 'grid-charging-supply.json']);
          if (receipt.sha256?.['grid-cold-supply.json']) addFile(['冷库可供电量时序 JSON', 'grid-cold-supply.json']);
          if (receipt.sha256?.['grid-food-thermal-supply.json']) addFile(['食品加热槽可供功率 JSON', 'grid-food-thermal-supply.json']);
          if (receipt.sha256?.['grid-hydraulic-supply.json']) addFile(['供水泵组可供功率 JSON', 'grid-hydraulic-supply.json']);
          if (receipt.sha256?.['grid-shore-supply.json']) addFile(['岸电馈线可供功率 JSON', 'grid-shore-supply.json']);
          if (receipt.sha256?.['grid-quay-crane-supply.json']) addFile(['岸桥馈线可供功率 JSON', 'grid-quay-crane-supply.json']);
          if (receipt.sha256?.['grid-shared-supply.json']) addFile(['共享馈线逐负荷分配 JSON', 'grid-shared-supply.json']);
          if (receipt.sha256?.['grid-mushroom-room-supply.json']) addFile(['菌房风机分配 JSON', 'grid-mushroom-room-supply.json']);
          if (receipt.sha256?.['grid-solar-dispatch.csv']) addFile(['光伏可用、调度与弃电 CSV', 'grid-solar-dispatch.csv']);
          if (receipt.sha256?.['grid-wind-dispatch.csv']) addFile(['风电可用、调度与弃电 CSV', 'grid-wind-dispatch.csv']);
        }).catch(() => {});
      }
      section.append(heading, files);
      const garmentRoutes = (node.resultBindings || [node.resultBinding]).filter(
        binding => ['garment-inspection-to-production', 'garment-revision-to-production'].includes(binding?.adapter));
      if (garmentRoutes.length) addFile(['逐工序事件 JSONL', 'operations-events.jsonl']);
      if (garmentRoutes.some(binding => binding.transfer.candidateRevision))
        addFile(['带版号工单 JSON', 'operations-garment-orders.json']);
      for (const {transfer, path} of garmentRoutes) {
        const row = document.createElement('p');
        const route = transfer.route === 'rework' ? '返修与复检' : '后整理与包装';
        const revision = transfer.candidateRevision ? ` · ${transfer.candidateRevision}` : '';
        row.textContent = `${transfer.sampleId}${revision} · ${route} · ${transfer.stations.join(' → ')} · `;
        const trace = document.createElement('a');
        trace.textContent = transfer.candidateRevision ? '依据的版型对比' : '依据的质检记录';
        trace.href = `/api/v1/projects/${encodeURIComponent(job.projectId)}/${path.split('/').map(encodeURIComponent).join('/')}`;
        row.append(trace);
        section.append(row);
      }
      panel.append(section);
    }
    if (node.solver === 'field-probe' && node.samplesArtifact) {
      const link = document.createElement('a');
      link.textContent = `${job.name} · ${node.id} · 下载场量查询 CSV`;
      link.href = `/api/v1/projects/${encodeURIComponent(job.projectId)}/${node.samplesArtifact.split('/').map(encodeURIComponent).join('/')}`;
      const row = document.createElement('p');
      row.append(link);
      if (node.seriesArtifact) {
        const series = document.createElement('a');
        series.textContent = '参考点时序 JSONL';
        series.href = `/api/v1/projects/${encodeURIComponent(job.projectId)}/${node.seriesArtifact.split('/').map(encodeURIComponent).join('/')}`;
        const results = document.createElement('span');
        row.append(' · ', series, results);
        const path = node.resultArtifact.split('/').map(encodeURIComponent).join('/');
        api(`/projects/${encodeURIComponent(job.projectId)}/${path}`).then(report => {
          const peaks = Object.entries(report.peakDisplacementM).map(([id, value]) =>
            `${id} ${number.format(value * 1000)} mm`);
          results.textContent = ` · ${report.frameCount} 帧 · 峰值位移 ${peaks.join('、')}`;
        }).catch(() => {});
      }
      panel.append(row);
    }
    const irrigation = node.solver === 'irrigation-search';
    const sizing = node.solver === 'battery-sizing';
    if ((!irrigation && !sizing && node.solver !== 'water-world-search') ||
        node.state !== 'succeeded' || !node.resultArtifact) continue;
    const section = document.createElement('article');
    section.className = 'job';
    section.textContent = `${job.name} · ${node.id} · 正在读取方案`;
    panel.append(section);
    const parts = node.resultArtifact.split('/').slice(0, -1).map(encodeURIComponent);
    const dir = `/projects/${encodeURIComponent(job.projectId)}/${parts.join('/')}`;
    const download = (label, filename) => {
      const link = document.createElement('a');
      link.textContent = label;
      link.href = '/api/v1' + dir + '/' + filename;
      return link;
    };
    const studyFile = sizing ? 'battery-sizing.json' : irrigation ? 'irrigation-study.json' : 'study.json';
    api(dir + '/' + studyFile).then(study => {
      const selected = sizing ? study.selected : study.candidates.find(candidate => candidate.id === study.selectedId);
      const count = study.candidates.filter(candidate => candidate.status === 'feasible').length;
      const heading = document.createElement('strong');
      heading.textContent = `${job.name} · ${node.id}`;
      const status = document.createElement('p');
      const purpose = sizing ? '并联数' : irrigation ? '灌溉用水' : labels[study.objective];
      status.textContent = `${selected ? '已选出方案' : '无可行方案'} · ${count}/${study.candidates.length} 个可行 · 最小化${purpose}`;
      const values = document.createElement('ul');
      if (sizing) {
        if (selected) {
          const count = document.createElement('li');
          count.textContent = `${study.seriesCells} 串 ${selected.parallelCells} 并 · ${selected.totalCells} 个电芯`;
          const voltage = document.createElement('li');
          voltage.textContent = `最低端电压 ${number.format(selected.minimumVoltageV)} V · 下限 ${number.format(study.minimumPackVoltageV)} V`;
          const energy = document.createElement('li');
          energy.textContent = `供电量 ${number.format(selected.servedDischargeWh)} Wh`;
          values.append(count, voltage, energy);
        }
      } else if (irrigation) {
        if (selected) {
          const allocation = document.createElement('li');
          allocation.textContent = `计划灌溉 ${number.format(selected.allocatedMm)} mm · 模型施用 ${number.format(selected.appliedMm)} mm`;
          const yieldRow = document.createElement('li');
          yieldRow.textContent = `干产量 ${number.format(selected.harvest.dryYieldTonnesPerHa)} 吨/公顷`;
          values.append(allocation, yieldRow);
          for (const item of selected.irrigation) {
            const row = document.createElement('li');
            row.textContent = `${item.date} · ${number.format(item.depthMm)} mm`;
            values.append(row);
          }
        }
      } else {
        for (const [metric, unit] of Object.entries(study.units)) {
          const row = document.createElement('li');
          row.textContent = `${labels[metric]} · 基准 ${number.format(study.candidates[0].metrics[metric])} ${unit}`;
          if (selected) row.textContent += ` · 选中 ${number.format(selected.metrics[metric])} ${unit}`;
          values.append(row);
        }
      }
      section.replaceChildren(heading, status);
      if (values.children.length) section.append(values);
      section.append(download('所有候选及约束结果', studyFile));
      if (selected) {
        const selectedFile = sizing ? 'selected-battery.json' : irrigation ? 'selected-crop.json' : 'selected-world.json';
        section.append(' · ', download('选中工况', selectedFile));
      }
    }).catch(error => { section.textContent = `读取方案失败 · ${error.message}`; });
  }
}
function showIndentationCurve(section, root, format) {
  const details = document.createElement('details');
  const caption = document.createElement('summary');
  caption.textContent = '力–位移曲线';
  details.append(caption);
  section.append(details);
  details.addEventListener('toggle', async () => {
    if (!details.open || details.childElementCount > 1) return;
    const status = document.createElement('p');
    status.textContent = '正在读取力–位移曲线';
    details.append(status);
    try {
      const [{samples}, summary] = await Promise.all([
        api(root + 'indentation-curve.json'), api(root + 'indentation-summary.json')
      ]);
      const canvas = document.createElement('canvas');
      canvas.width = 560;
      canvas.height = 275;
      canvas.style.maxWidth = '100%';
      canvas.setAttribute('role', 'img');
      canvas.setAttribute('aria-label', '压入量（mm）与垂直反力（N）的时序曲线');
      drawIndentationCurve(canvas, samples);
      status.textContent = `峰值反力 ${format.format(summary.peakVerticalReactionN)} N · ` +
        `峰值压入 ${format.format(summary.peakIndentationM * 1000)} mm · ${summary.sampleCount} 帧`;
      status.before(canvas);
    } catch {
      status.textContent = '力–位移曲线读取失败';
    }
  });
}

function drawIndentationCurve(canvas, samples) {
  const ctx = canvas.getContext('2d');
  const x = samples.map(row => row.indentationM * 1000);
  const y = samples.map(row => row.verticalReactionN);
  const x0 = Math.min(...x), y0 = Math.min(0, ...y);
  const dx = Math.max(1e-6, Math.max(...x) - x0), dy = Math.max(1e-6, Math.max(...y) - y0);
  const left = 70, top = 30, width = canvas.width - left - 24, height = canvas.height - top - 50;
  const px = value => left + width * (value - x0) / dx;
  const py = value => top + height * (1 - (value - y0) / dy);
  const ticks = new Intl.NumberFormat(undefined, {maximumSignificantDigits: 4});
  ctx.fillStyle = '#fff';
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  ctx.font = '12px system-ui';
  ctx.fillStyle = '#243349';
  ctx.strokeStyle = '#b8c2ce';
  for (let i = 0; i <= 4; i++) {
    const ax = x0 + i * dx / 4, ay = y0 + i * dy / 4;
    ctx.beginPath();
    ctx.moveTo(left, py(ay));
    ctx.lineTo(left + width, py(ay));
    ctx.stroke();
    ctx.fillText(ticks.format(ay), 8, py(ay) + 4);
    ctx.fillText(ticks.format(ax), px(ax) - 6, top + height + 18);
  }
  ctx.fillText('垂直反力（N）', 8, 16);
  ctx.fillText('压入量（mm）', left + width / 2 - 35, canvas.height - 8);
  ctx.strokeStyle = '#126779';
  ctx.lineWidth = 2;
  ctx.beginPath();
  ctx.moveTo(px(x[0]), py(y[0]));
  for (let i = 1; i < x.length; i++) ctx.lineTo(px(x[i]), py(y[i]));
  ctx.stroke();
}

function renderGarmentInspection(section, inspection) {
  const overview = document.createElement('p');
  const verdict = inspection.verdict === 'pass' ? '合格' : '不合格';
  overview.textContent = `仿真质检 ${verdict} · 规程 ${inspection.policyId} · ` +
    `${inspection.nonconformanceCount} 项待处理 / ${inspection.checkCount} 项`;
  section.append(overview);
  if (inspection.nonconformanceCount === 0) return;
  const details = document.createElement('details');
  const title = document.createElement('summary');
  title.textContent = '查看超限与缺项';
  const rows = document.createElement('ul');
  const labels = {maximumTensileStrain:'最大拉伸主应变', maximumCompressiveStrain:'最大压缩主应变',
    maximumFinalSeamGapM:'末态最大缝距', maximumPeakSeamReactionN:'峰值缝线反力',
    minimumStopSeconds:'仿真时长', maximumSampleIntervalSeconds:'采样间隔'};
  const format = new Intl.NumberFormat(undefined, {maximumSignificantDigits:5});
  const units = {m:[1000,' mm'], N:[1,' N'], s:[1,' s'], 1:[100,'%']};
  for (const check of inspection.checks.filter(check => check.status !== 'pass')) {
    const row = document.createElement('li');
    if (check.status === 'missing') {
      row.textContent = `${check.target} · 缺少规程指定的${check.scope === 'seam' ? '缝线' : '裁片'}`;
    } else {
      const [factor, suffix] = units[check.unit];
      const value = number => format.format(number * factor) + suffix;
      const comparator = check.comparison === 'at-most' ? '上限' : '下限';
      const spot = check.location;
      const position = spot?.triangleIndex === undefined ? '' : ` · 三角形 ${spot.triangleIndex}`;
      const timing = spot ? ` · ${format.format(spot.timeSeconds)} s` : '';
      row.textContent = `${check.target} · ${labels[check.metric]} ${value(check.observed)} · ` +
        `${comparator} ${value(check.limit)}${position}${timing}`;
    }
    rows.append(row);
  }
  details.append(title, rows);
  section.append(details);
}

async function showGarmentStrain(section, root) {
  const details = document.createElement('details');
  const title = document.createElement('summary');
  title.textContent = '裁片应变图';
  details.append(title);
  section.append(details);
  details.addEventListener('toggle', async () => {
    if (!details.open || details.childElementCount > 1) return;
    const status = document.createElement('p');
    status.textContent = '正在读取裁片应变';
    details.append(status);
    try {
      const [strain, geometry] = await Promise.all([
        api(root + 'garment-strain.json'), api(root + 'garment-rest-mesh.json')
      ]);
      const panels = Object.entries(strain.panels);
      const panel = document.createElement('select');
      panel.setAttribute('aria-label', '裁片');
      for (const [name] of panels) panel.add(new Option(name, name));
      const metric = document.createElement('select');
      metric.setAttribute('aria-label', '应变指标');
      metric.add(new Option('拉伸', '0'));
      metric.add(new Option('压缩', '1'));
      const canvas = document.createElement('canvas');
      canvas.width = 480;
      canvas.height = 320;
      canvas.style.maxWidth = '100%';
      canvas.setAttribute('role', 'img');
      const percent = new Intl.NumberFormat(undefined, {style:'percent', maximumFractionDigits:3});
      const location = document.createElement('p');
      status.before(panel, metric, canvas);
      status.after(location);
      const refresh = () => {
        const column = Number(metric.value);
        const sign = column === 0 ? 1 : -1;
        const result = strain.panels[panel.value];
        const mesh = geometry.panels[panel.value];
        const peak = column === 0 ? result.peakMaximumPrincipal : result.peakMinimumPrincipal;
        const range = Math.max(0, ...panels.flatMap(([, values]) =>
          values.finalTriangles.map(row => sign * row[column])));
        plotGarmentPanel(canvas, mesh, result.finalTriangles.map(row => Math.max(0, sign * row[column])),
                         range, column, sign * peak.value > 0 ? peak.triangleIndex : -1);
        status.textContent = `末态参考裁片投影 · 色阶 0–${percent.format(range)} · 描边为采样峰值所在三角形`;
        const edges = peak.sourceEdgeIds.length ? ` · 原版型边 ${peak.sourceEdgeIds.join('、')}` : '';
        const seams = peak.seamIds.length ? ` · 缝线 ${peak.seamIds.join('、')}` : '';
        const position = peak.deformedCentroidM.map(value => value.toFixed(3)).join(', ');
        const label = column === 0 ? '最大主应变' : '最小主应变';
        location.textContent = `${panel.value} · ${label} ${percent.format(peak.value)} · ` +
          `${peak.timeSeconds.toFixed(3)} s · 三角形 ${peak.triangleIndex} · (${position}) m${edges}${seams}`;
        canvas.setAttribute('aria-label', `${panel.value} 末态${metric.selectedOptions[0].text}应变图`);
      };
      panel.onchange = metric.onchange = refresh;
      refresh();
    } catch {
      status.textContent = '裁片应变读取失败';
    }
  });
}

function plotGarmentPanel(canvas, mesh, values, range, column, hotspot) {
  const subtract = (a, b) => a.map((value, i) => value - b[i]);
  const dot = (a, b) => a.reduce((sum, value, i) => sum + value * b[i], 0);
  const unit = a => {
    const norm = Math.hypot(...a);
    return a.map(value => value / norm);
  };
  const [a, b, c] = mesh.triangles[0].map(index => mesh.verticesM[index]);
  const u = unit(subtract(b, a));
  const ac = subtract(c, a);
  const v = unit(subtract(ac, u.map(value => value * dot(u, ac))));
  const points = mesh.verticesM.map(point => {
    const relative = subtract(point, a);
    return [dot(relative, u), dot(relative, v)];
  });
  const xs = points.map(p => p[0]), ys = points.map(p => p[1]);
  const minX = Math.min(...xs), maxY = Math.max(...ys);
  const scale = Math.min((canvas.width - 24) / (Math.max(...xs) - minX),
                         (canvas.height - 24) / (maxY - Math.min(...ys)));
  const ctx = canvas.getContext('2d');
  ctx.clearRect(0, 0, canvas.width, canvas.height);
  const draw = face => {
    ctx.beginPath();
    for (const index of face) {
      const [x, y] = points[index];
      ctx.lineTo(12 + (x - minX) * scale, 12 + (maxY - y) * scale);
    }
    ctx.closePath();
  };
  mesh.triangles.forEach((face, index) => {
    draw(face);
    const fraction = range > 0 ? values[index] / range : 0;
    ctx.fillStyle = `hsl(${column === 0 ? 12 : 215} 76% ${96 - 55 * fraction}%)`;
    ctx.fill();
    ctx.lineWidth = 0.6;
    ctx.strokeStyle = '#64748b';
    ctx.stroke();
  });
  if (hotspot >= 0) {
    draw(mesh.triangles[hotspot]);
    ctx.lineWidth = 2.5;
    ctx.strokeStyle = '#111827';
    ctx.stroke();
  }
}

function renderTextileResult(panel, job, node, bindings) {
  const labels = {'released':'已放行', 'drying-incomplete':'干燥未完成', 'moisture-hold':'含水率待复核',
    'after-horizon':'超出排程时窗'};
  const section = document.createElement('article');
  section.className = 'job';
  const heading = document.createElement('strong');
  heading.textContent = `${job.name} · ${node.asset?.id ?? node.id} · 批次放行`;
  const items = document.createElement('ul');
  for (const {transfer} of bindings) {
    const row = document.createElement('li');
    row.textContent = `${transfer.batchId} · ${labels[transfer.status]} · 干布 ${transfer.dryMassGrams / 1000} kg`;
    items.append(row);
  }
  const link = document.createElement('a');
  const directory = node.resultArtifact.split('/').slice(0, -1).map(encodeURIComponent).join('/');
  link.textContent = '检验与包装工单 CSV';
  link.href = `/api/v1/projects/${encodeURIComponent(job.projectId)}/${directory}/operations-jobs.csv`;
  section.append(heading, items, link);
  panel.append(section);
}

function renderArrivalResult(panel, job, node, summary, sourceLabel) {
  const section = document.createElement('article');
  section.className = 'job';
  const heading = document.createElement('strong');
  const transfer = node.resultBinding.transfer;
  heading.textContent = `${job.name} · ${transfer.facilityId}`;
  const quantities = document.createElement('p');
  quantities.textContent = summary;
  const prefix = `/api/v1/projects/${encodeURIComponent(job.projectId)}/`;
  const download = (label, path) => {
    const anchor = document.createElement('a');
    anchor.textContent = label;
    anchor.href = prefix + path.split('/').map(encodeURIComponent).join('/');
    return anchor;
  };
  const worklist = node.resultArtifact.slice(0, node.resultArtifact.lastIndexOf('/') + 1) + 'operations-jobs.csv';
  section.append(heading, quantities, download('工单明细 CSV', worklist), ' · ',
    download(sourceLabel, node.resultBinding.path));
  panel.append(section);
}
$('#newProject').onclick=async()=>{const name=prompt('项目名称');if(!name)return;const p=await api('/projects',{method:'POST',body:JSON.stringify({name})});state.projects.push(p);await selectProject(p.id)};
$('#addNode').onclick=()=>{state.nodes.push({id:'task-'+(state.nodes.length+1),command:state.commands[0]||'',args:[],dependsOn:state.nodes.length?[state.nodes.at(-1).id]:[]});renderNodes()};
$('#run').onclick=async()=>{if(!state.project)return alert('请先选择项目');try{const worldRevision=state.nodes.some(node=>node.assetId||node.assetBindings||node.fieldProbe)?state.world?.revision:undefined;await api('/jobs',{method:'POST',body:JSON.stringify({projectId:state.project.id,name:$('#workflowName').value,nodes:state.nodes,worldRevision})})}catch(e){alert(e.message)}};
document.querySelectorAll('nav button').forEach(b=>b.onclick=()=>{document.querySelectorAll('nav button,.tab').forEach(x=>x.classList.remove('active'));b.classList.add('active');$('#'+b.dataset.tab).classList.add('active')});
$('#leftResult').onchange=$('#rightResult').onchange=compare;
const ws=new WebSocket(`${location.protocol==='https:'?'wss':'ws'}://${location.host}/ws`);ws.onmessage=e=>{const x=JSON.parse(e.data);if(x.type==='job'){const i=state.jobs.findIndex(j=>j.id===x.job.id);if(i<0)state.jobs.unshift(x.job);else state.jobs[i]=x.job;renderJobs();renderResults();$('#events').insertAdjacentHTML('afterbegin',`<div class="event"><b>${esc(x.job.name)}</b><small>${x.job.state} · ${new Date(x.timestamp*1000).toLocaleTimeString()}</small></div>`)}};
load().catch(e=>document.body.innerHTML=`<pre>${esc(e.message)}</pre>`);

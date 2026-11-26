const $=s=>document.querySelector(s), state={projects:[],jobs:[],commands:[],solvers:[],project:null,nodes:[]};
async function api(path,options={}){const r=await fetch('/api/v1'+path,{headers:{'Content-Type':'application/json'},...options});const v=await r.json();if(!r.ok)throw Error(v.error||r.statusText);return v}
function esc(v){return String(v).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))}
async function load(){const [cap,p,j]=await Promise.all([api('/capabilities'),api('/projects'),api('/jobs')]);state.commands=cap.commands;state.solvers=cap.solvers;state.projects=p.projects;state.jobs=j.jobs;renderAll()}
function renderAll(){renderProjects();renderNodes();renderJobs();renderSolvers();renderResults()}
function renderProjects(){$('#projects').innerHTML=state.projects.map(p=>`<div class="project ${state.project?.id===p.id?'active':''}" data-id="${p.id}"><b>${esc(p.name)}</b><small>${p.id}</small></div>`).join('')||'<div class="empty">尚无项目</div>';document.querySelectorAll('.project').forEach(e=>e.onclick=()=>selectProject(e.dataset.id))}
async function selectProject(id){state.project=state.projects.find(p=>p.id===id);const t=await api(`/projects/${id}/tree`);$('#tree').className='tree';$('#tree').innerHTML=t.nodes.map(n=>`<div title="${esc(n.path)}">${esc(n.name)} <small>${n.size} B</small></div>`).join('')||'<div class="empty">暂无成果文件</div>';renderProjects()}
function renderNodes(){$('#canvas').innerHTML=state.nodes.map((n,i)=>`<div class="node" data-i="${i}"><span class="index">${i+1}</span><div><b>${esc(n.id)}</b><small>${esc(n.solver || n.command)} · 依赖 ${esc(n.dependsOn.join(', ')||'无')}</small></div><button data-delete="${i}">删除</button></div>`).join('')||'<div class="empty">添加节点，构建 CAD → CAE → CAM → 检验 → 归档任务图</div>';document.querySelectorAll('.node').forEach(e=>e.onclick=ev=>{if(!ev.target.dataset.delete)editNode(+e.dataset.i)});document.querySelectorAll('[data-delete]').forEach(e=>e.onclick=ev=>{ev.stopPropagation();state.nodes.splice(+e.dataset.delete,1);renderNodes()})}
function editNode(i) {
  const node = state.nodes[i];
  $('#params').innerHTML = '<label for="pId">节点 ID</label><input id="pId"><label for="pCmd">求解器或命令</label><select id="pCmd"></select><label for="pArgs">参数（每行一个）</label><textarea id="pArgs"></textarea><label for="pDeps">依赖（逗号分隔）</label><input id="pDeps"><button id="saveNode">保存</button>';
  const select = $('#pCmd');
  for (const solver of state.solvers.filter(s => s.available))
    select.add(new Option(solverLabels[solver.id] || solver.id, 'solver/' + solver.id));
  for (const command of state.commands) select.add(new Option(command, 'command/' + command));
  select.value = node.solver ? 'solver/' + node.solver : 'command/' + node.command;
  $('#pId').value = node.id;
  $('#pArgs').value = node.args.join('\n');
  $('#pDeps').value = node.dependsOn.join(',');
  $('#saveNode').onclick = () => {
    const [kind, selected] = select.value.split('/');
    delete node.command;
    delete node.solver;
    node[kind] = selected;
    const oldId = node.id;
    node.id = $('#pId').value.trim();
    if (oldId !== node.id) {
      for (const other of state.nodes) other.dependsOn = other.dependsOn.map(dep => dep === oldId ? node.id : dep);
    }
    node.args = $('#pArgs').value.split('\n').filter(Boolean);
    node.dependsOn = $('#pDeps').value.split(',').map(x => x.trim()).filter(Boolean);
    renderNodes();
  };
}
function renderJobs(){$('#jobs').innerHTML=state.jobs.map(j=>`<div class="job"><header><b>${esc(j.name)}</b><span class="state-${j.state}">${j.state}</span></header><small>${j.id} · ${new Date(j.createdAt*1000).toLocaleString()}</small><div class="progress"><i style="width:${j.progress}%"></i></div><div>${j.nodes.map(n=>`${esc(n.id)}: <span class="state-${n.state}">${n.state}</span>`).join(' · ')}</div>${!['succeeded','failed','cancelled','blocked'].includes(j.state)?`<button data-cancel="${j.id}">取消</button>`:''}${['failed','cancelled','blocked'].includes(j.state)?`<button data-retry="${j.id}">重试</button>`:''}</div>`).join('')||'<div class="empty">暂无任务</div>';document.querySelectorAll('[data-cancel]').forEach(e=>e.onclick=()=>api(`/jobs/${e.dataset.cancel}/cancel`,{method:'POST'}));document.querySelectorAll('[data-retry]').forEach(e=>e.onclick=()=>api(`/jobs/${e.dataset.retry}/retry`,{method:'POST'}))}
const solverLabels = {
  nonlinear: '有限变形与材料塑性', contact: '接触与摩擦', 'structural-dynamics': '结构动力',
  fatigue: '疲劳寿命', fracture: '相场断裂', multiphysics: '热弹耦合',
  'fluid-structure': '流固耦合', 'casting-optimization': '分支浇道优化',
};
function renderSolvers() {
  const rows = state.solvers.map(solver => {
    const row = document.createElement('div');
    row.className = 'solver ' + (solver.available ? 'ready' : 'required');
    const name = document.createElement('button');
    name.textContent = solverLabels[solver.id] || solver.id;
    name.disabled = !solver.available;
    name.title = '添加工作流节点';
    name.onclick = () => {
      $('#addNode').click();
      const node = state.nodes.at(-1);
      node.solver = solver.id;
      delete node.command;
      if (solverLabels[solver.id]) {
        node.args = [solver.command === 'advanced-cae' ? 'input.case' : 'input.json', 'artifacts/' + node.id];
      }
      renderNodes();
      editNode(state.nodes.length - 1);
    };
    const metadata = document.createElement('small');
    metadata.textContent = (solver.available ? solver.command : '当前构建未启用') + ' · ' + solver.maturity;
    row.append(name, metadata);
    return row;
  });
  $('#solvers').replaceChildren(...rows);
}
function renderResults(){const opts=state.jobs.map(j=>`<option value="${j.id}">${esc(j.name)} · ${j.state}</option>`).join('');$('#leftResult').innerHTML=opts;$('#rightResult').innerHTML=opts;compare()}
function compare(){const a=state.jobs.find(j=>j.id===$('#leftResult').value),b=state.jobs.find(j=>j.id===$('#rightResult').value);if(a&&b)$('#comparison').textContent=JSON.stringify({left:{state:a.state,nodes:a.nodes.map(n=>({id:n.id,state:n.state,exitCode:n.exitCode}))},right:{state:b.state,nodes:b.nodes.map(n=>({id:n.id,state:n.state,exitCode:n.exitCode}))}},null,2)}
$('#newProject').onclick=async()=>{const name=prompt('项目名称');if(!name)return;const p=await api('/projects',{method:'POST',body:JSON.stringify({name})});state.projects.push(p);state.project=p;renderProjects()};
$('#addNode').onclick=()=>{state.nodes.push({id:'task-'+(state.nodes.length+1),command:state.commands[0]||'',args:[],dependsOn:state.nodes.length?[state.nodes.at(-1).id]:[]});renderNodes()};
$('#run').onclick=async()=>{if(!state.project)return alert('请先选择项目');try{await api('/jobs',{method:'POST',body:JSON.stringify({projectId:state.project.id,name:$('#workflowName').value,nodes:state.nodes})})}catch(e){alert(e.message)}};
document.querySelectorAll('nav button').forEach(b=>b.onclick=()=>{document.querySelectorAll('nav button,.tab').forEach(x=>x.classList.remove('active'));b.classList.add('active');$('#'+b.dataset.tab).classList.add('active')});
$('#leftResult').onchange=$('#rightResult').onchange=compare;
const ws=new WebSocket(`${location.protocol==='https:'?'wss':'ws'}://${location.host}/ws`);ws.onmessage=e=>{const x=JSON.parse(e.data);if(x.type==='job'){const i=state.jobs.findIndex(j=>j.id===x.job.id);if(i<0)state.jobs.unshift(x.job);else state.jobs[i]=x.job;renderJobs();renderResults();$('#events').insertAdjacentHTML('afterbegin',`<div class="event"><b>${esc(x.job.name)}</b><small>${x.job.state} · ${new Date(x.timestamp*1000).toLocaleTimeString()}</small></div>`)}};
load().catch(e=>document.body.innerHTML=`<pre>${esc(e.message)}</pre>`);

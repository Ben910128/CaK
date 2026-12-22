'use strict';
const $=s=>document.querySelector(s), app=$('#app'),dialog=$('#dialog')
const esc=x=>String(x??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;').replaceAll("'",'&#39;')
const basename=x=>x.split('/').at(-1)
const B=(a,t,cl='plain',v='',disable=false)=>`<button type="button" class="${cl}" data-click="${a}" data-id="${esc(v)}" ${disable?'disabled':''}>${t}</button>`
const pill=(s,cl='')=>`<span class="pill ${cl}">${esc(s)}</span>`
const chips=xs=>xs.map(x=>`<span class="chip">${esc(x)}</span>`).join('')||'<small>无</small>'
const option=(x,k,t=x)=>`<option value="${esc(x)}" ${x===k?'selected':''}>${esc(t)}</option>`
const options=(xs,k)=>xs.map(x=>option(x,k)).join('')
const grid=(head,rows)=>`<table><thead><tr>${head.map(t=>'<th>'+t+'</th>').join('')}</tr></thead><tbody>${rows.join('')||`<tr><td colspan="${head.length}" class="empty">暂无记录</td></tr>`}</tbody></table>`
const row=(xs,cl='')=>`<tr class="${cl}">${xs.map(x=>'<td>'+x+'</td>').join('')}</tr>`
const logo=`<svg class="logo" viewBox="0 0 32 32"><rect width="32" height="32" rx="9" fill="#5145d6"/><path d="M8 9H23V16H9V23H24" stroke="white" stroke-width="2" fill="none"/><g fill="white"><circle cx="8" cy="9" r="3"/><circle cx="23" cy="16" r="3"/><circle cx="9" cy="16" r="3"/><circle cx="24" cy="23" r="3"/></g></svg>`
let project,C='',X,D,R,view='project',drawer='',selected=0,highlight='',list=false,undo=[],redo=[],dirty=false,actor=localStorage.getItem('cak.actor')??localStorage.getItem('cok.actor')??'',timer,profile,base,pending=false,busy=false,zoom=1
const notify=s=>{if(dialog.open&&$('[data-error]')){$('[data-error]').textContent=s;return}clearTimeout(timer);$('#toast').textContent=s;timer=setTimeout(()=>$('#toast').textContent='',4200)}
async function api(action,params={}){
 const res=await fetch('/api',{method:'POST',headers:{'X-Review':$('meta[name=review]').content,'Content-Type':'application/json'},body:JSON.stringify({action,campaign:C,...params})})
 if(!res.ok&&res.status===403)throw Error('服务已重新启动，请刷新页面')
 const data=await res.json()
 if(data.error)throw Error(data.error+(data.requestId?' · 诊断编号 '+data.requestId:''))
 return data
}
const handoff=new URLSearchParams(location.search)
function currentTask(){
 const task=handoff.get('task')||''
 return /^[a-zA-Z0-9_-]{1,48}$/.test(task)&&(!handoff.has('review')||C===handoff.get('review'))?task:''
}
function resumeHelp(version){
 const task=currentTask()
 if(!task)return
 const note=version?'本次发布的基线已校验。版本 '+esc(version):'先核对公共宏、执行顺序和参数，处理待审项。填写审核人后选择「确认基线」并「确认并发布」。只保存草稿会保留待审状态。'
 modal('回到 VS Code 继续',`<p>${note}</p><p>在同一项目的 Codex 对话中输入</p><p><code style="user-select:all">$cak resume --task ${esc(task)}</code></p><p>使用 Copilot 时，选择 CaK 后输入「继续任务 ${esc(task)}」。</p><p>主控会重新校验任务范围内的基线，复用有效结果。属性审核独立记录。</p>`)
}
function modal(title,body,actions='',wide=false){
 dialog.className=wide?'wide':''
 dialog.innerHTML=`<div class="modalHead"><h2 class="grow">${esc(title)}</h2>${B('close','关闭')}</div><div class="body">${body}</div><div class="actions"><div data-error></div>${actions||B('close','返回','main')}</div>`
 if(!dialog.open)dialog.showModal()
}
const stages=['项目初始化','公共宏审核','执行 DAG','标准化 SAS','字段血缘图','属性发现','模板归纳','属性匹配','知识交付']
let stage=1,fieldKey='',published=null,cleanDraft=''
const todo=()=>R.issues.filter(q=>!q.reason||q.block)
const usedMacros=()=>new Set(R?.profiles.map(m=>m.id)||[])
const fieldId=a=>JSON.stringify([a.version,a.field])
const gtCampaign='deposit/campaign1'
const hasGroundExample=()=>(document.documentElement.dataset.sample==='1'||project.root.endsWith('advanced'))&&project.campaigns.some(c=>c.name===gtCampaign&&c.count)
async function openGround(demo=false){
 if(!hasGroundExample())throw Error('此原型使用高级样例 deposit/campaign1')
 if(C!==gtCampaign||!X)await openCampaign(gtCampaign,1)
 if(C!==gtCampaign||!X)return
 if(!document.getElementById('gtStyle')){
  const css=document.createElement('link');css.rel='stylesheet';css.href='/ground.css';css.id='gtStyle'
  document.head.append(css)
 }
 if(typeof CaKGround==='undefined')await new Promise((resolve,reject)=>{
  const js=document.createElement('script')
  js.onload=resolve;js.onerror=()=>reject(Error('请重新启动复杂样例服务以加载审核页'))
  js.src='/ground.js';document.head.append(js)
 })
 const prev=stage
 app.className=''
 app.innerHTML='<main id="gtRoot"></main>'
 const data={campaign:C,preview:X.preview,attrs:X.report.attributes,steps:R.steps,nodes:R.nodes}
 CaKGround.start($('#gtRoot'),data,{demo,back:()=>{
  if(new URLSearchParams(location.search).has('gt'))history.replaceState(null,'',location.pathname)
  show(prev)
 }})
}
function header(){
 const active=X&&stage>1
 const frozen=published&&stage>=4
 return `<header><div class="brand">${logo} CaK · Code as Knowledge ${pill('v'+document.documentElement.dataset.version)}</div>
 ${B('intake-diagnostics','诊断日志','link')}
 ${C&&skippedFor(C).length?B('intake-skipped','跳过 '+skippedFor(C).length+' 项','plain',C):''}
 ${document.documentElement.dataset.cak?pill(project.root.split(/[\\/]/).pop(),'ok'):project.root.endsWith('discovery_lab')?pill('属性样例','warn'):project.root.endsWith('advanced')?pill('复杂样例','warn'):project.root.endsWith('example')?pill('隔离示例','warn'):pill('本机工作区','ok')}
 ${X?'<b class="campaignName">'+esc(C)+'</b>':''}
 ${dirty?pill('草稿未保存','warn'):''}
 <span class="grow"></span>${hasGroundExample()&&(!C||C===gtCampaign)&&!published?B('gt','GT 审核原型','link'):''}${currentTask()?B('harness','VS Code 续跑','link'):''}${B('history','审批记录')}
 <input class="actor" aria-label="审核人" placeholder="审核人姓名" value="${esc(actor)}">
 ${stage>=6?B('k-export','导出分析 JSON',''):frozen?B('fork','派生可编辑草稿','main'):active?B('save','保存草稿','')+B('confirm','确认基线','main'):B('refresh','重新扫描','main')}</header>
 <nav class="flow" aria-label="审核流程">${stages.map((name,i)=>`<button data-click="stage" data-id="${i+1}" ${stage===i+1?'aria-current="step"':''} ${i>=2&&!X?'disabled':''}><span>0${i+1}</span>${name}</button>`).join('')}</nav>`
}
function clearSession(){
 resetKnowledge()
 C='';X=D=R=published=null;fieldKey='';dirty=false;undo=[];redo=[];drawer='';highlight='';list=false;zoom=1;pending=false
}
async function home(){
 if(dirty&&!confirm('重新扫描会放弃未保存的修改。继续吗？'))return
 const p=await api('project')
 clearSession();project=p;dialog.close();show(1)
 const incoming=handoff.get('intake')
 if(incoming&&/^[a-z0-9]{9}$/i.test(incoming)&&document.documentElement.dataset.cak){
  handoff.delete('intake')
  const env=await api('env')
  return env.settings.host?startView(env,incoming.toUpperCase()):environmentView(env.settings)
 }
 const available=p.campaigns.filter(c=>c.count)
 const review=handoff.get('review')
 if(review&&available.some(c=>c.name===review))return openCampaign(review,3)
 const gt=new URLSearchParams(location.search).get('gt')
 if(hasGroundExample()&&['demo','review'].includes(gt))return openGround(gt==='demo')
 const delivery=new URLSearchParams(location.hash.slice(1)).get('delivery')
 if(delivery&&available.some(c=>c.name===delivery)){
  history.replaceState(null,'',location.pathname);return openCampaign(delivery,9)
 }
 if(available.length===1)await openCampaign(available[0].name,1)
}
async function openCampaign(c,next){
 if(X&&C===c)return show(next)
 if(dirty&&!confirm('切换 Campaign 会放弃当前未保存的修改。继续吗？'))return
 const x=await api('inspect',{campaign:c})
 clearSession();C=c;applyInspection(x,true);show(next)
}
function show(next){
 if(next>=3&&!X)return notify('请先在项目初始化中选择 Campaign')
 if(published&&next<4)published=null
 stage=next;view=['','project','macros','review','sas','fields','discovery','templates','matching','delivery'][next]
 if(stage===3){render();center(selected);return}
 window.scrollTo(0,0)
 app.className=''
 if(stage>=6)return knowledgeView()
 if(stage>=4)return outputs()
 const init=stage===1
 const used=usedMacros()
 const usedCount=project.macros.filter(m=>used.has(m.id)).length
 const title=init?'项目初始化':'公共宏审核'
 app.innerHTML=header()+`<main class="content"><div class="intro"><div class="grow"><h1>${title}</h1>
 <p class="muted">${init?'已扫描 '+project.campaigns.length+' 个 Campaign 和 '+project.macros.length+' 个宏定义。选择 Campaign 后可以切换步骤。':X?esc(C)+' 的执行脚本使用了 '+usedCount+' 个宏定义。点击宏名查看原文、输入输出与审核记录。':'可先审核项目宏库，再回到第一步选择 Campaign。'}</p></div>
 <input type="search" class="queue" placeholder="${init?'搜索 Campaign':'搜索宏名或路径'}">
 ${init&&document.documentElement.dataset.cak?B('intake-env','环境设置')+B('intake-paths','全局路径映射')+B('intake-start','按 ID 分析','main'):''}
 ${init?B('help','目录说明',''):''}
 ${X?B('stage',init?'审核公共宏 →':'编辑执行 DAG →','main',stage+1):''}</div>
 ${init?'<div class="path">'+esc(project.root)+'</div>':''}
 ${project.warnings.map(x=>'<p class="notice warn">'+esc(x)+'</p>').join('')}
 ${init?project.campaigns.filter(c=>skippedFor(c.name).length).map(c=>B('intake-skipped',esc(c.name)+' · 跳过 '+skippedFor(c.name).length+' 项','plain',c.name)).join(''):''}
 <div id="queue"></div>
 ${X&&init?inventory():''}
 ${!init&&X?parameters():''}</main>`
 queue()
}
function evidence(f){
 if(f.obsolete)return '旧版标记'
 if(f.reason!=='最近成功')return f.reason
 const latest=X.latest.get(f.group)
 return latest&&f.logs.some(l=>l.status==='SUCCESS'&&l.rank[0]===latest[0]&&l.rank[1]===latest[1])?'最近成功':'较早成功记录'
}
function inventory(){
 return `<div class="sectionTitle"><h2>${esc(C)} · 文件选择</h2>${pill(D.order.length+' 个执行节点','ok')}<small>点击文件名查看源码，在执行 DAG 中修改选择。</small></div>
 <div class="box">${grid(['SAS 文件','本次选择','版本证据','执行日志'],X.files.map(f=>{
 const i=D.order.indexOf(f.path)
 return row([B('source',esc(f.path.slice(('campaigns/'+C+'/').length)),'link',f.path),i>=0?pill('执行 '+String(i+1).padStart(2,'0'),'ok'):pill(f.obsolete?'已排除':'候选',f.obsolete?'warn':''),esc(evidence(f)),f.logs.map(l=>B('source',esc(l.run+' · '+l.status),'link',l.path)).join(' ')||'—'])
 }))}</div>`
}
function parameters(){
 const vars=R.variables.filter(v=>v.nodes.length)
 return `<div class="sectionTitle"><h2>Campaign 宏变量</h2>${pill(vars.length+' 个绑定')}<small>按当前 Session 的执行顺序取值，应用后自动更新代码和血缘。</small></div>
 <div class="box">${grid(['变量','当前分析值','来源','影响脚本'],vars.map(v=>row([B('var',esc(varName(v)),'link mono',v.id),v.value==null?input(v):B('var',esc(v.value)+' ✎','link',v.id),pill(v.source),chips(v.nodes.map(nodeLabel))])))}</div>`
}
function queue(q=''){
 const has=s=>s.toLowerCase().includes(q.toLowerCase())
 let text=''
 if(view==='project'){
 const items=project.campaigns.filter(c=>has(c.name))
 text=grid(['Campaign','SAS 文件','运行日志','当前状态','已确认版本',''],items.map(c=>row([
 B('open','<b>'+esc(c.name)+'</b>','link',c.name,!c.count),c.count,c.logs,C===c.name&&dirty?pill('未保存','warn'):c.draft?pill('草稿','warn'):c.versions.length?pill('已发布','ok'):pill('待审核'),
 c.versions.slice().reverse().map(v=>B('base',esc(v.id),'link',JSON.stringify([c.name,v.id]))).join(' ')||'—',
 B('pickCampaign',C===c.name?'已选择':'选择','',c.name,!c.count||C===c.name)+B('open','审核执行图 →','link',c.name,!c.count)],C===c.name?'current':'')))
 if(!items.length&&!project.campaigns.length)text=`<div class="pad"><h2>从第一个 Campaign 开始</h2>${help()}${B('refresh','我已放好，重新扫描','main')}</div>`
 }else{
 const used=usedMacros()
 const macros=project.macros.filter(m=>has(m.name+m.path)).sort((a,b)=>Number(used.has(b.id))-Number(used.has(a.id)))
 text=grid(['宏定义与位置','本次调用','类型','输入','输出','嵌套调用','审核状态'],macros.map(m=>row([
 B('macro','%'+esc(m.name),'link',m.id)+`<div class="path">${esc(m.path)} · L${m.line}</div>`,used.has(m.id)?pill('已引用','ok'):'—',pill(m.type)+(m.dynamic?pill('动态','warn'):''),chips(m.inputs),chips(m.outputs),chips(m.nested),B('macro',m.review?'已确认 v'+m.review.version:m.proposal?'待核对建议':'查看并审核','',m.id)])))
 }
 $('#queue').innerHTML='<div class="box">'+text+'</div>'
}
function help(){return `<pre>${esc(project.root)}
  source/campaigns/TD/      一个 Campaign 一个文件夹
  source/logs/TD/           对应日志，可按批次分目录
  source/macros/            公共 Macro 库
  source/includes/          公共配置与 Include
  metadata/source_tables/   可选 CSV，列名 table,column
  output/TD/                审核后生成的版本</pre>
 <p>TD 可替换成任意 Campaign 名。原始公共路径在 config.json 的 paths 中映射。扫描只读取本地目录，不运行 SAS。</p>`}
async function macro(id){
 profile=await api('macro',{id});let m=profile
 modal('%'+m.name,`<div class="path">${esc(m.path)} · L${m.line} · ${esc(m.id)}</div>
 <p>${pill(m.type)} ${m.dynamic?pill('存在动态逻辑，需人工核对','warn'):''}</p>
 <div class="two"><section><h3>输入表</h3>${chips(m.inputs)}<h3>变量</h3>${chips(m.variables)}<h3>字段引用</h3>${chips(m.fields)}</section>
 <section><h3>输出表</h3>${chips(m.outputs)}<h3>写入变量与副作用</h3>${chips([...m.sets,...m.effects])}<h3>嵌套宏与 Include</h3>${chips([...m.nested,...m.includes])}</section></div>
 <h3>定义原文</h3><pre>${esc(m.source)}</pre>
 <details><summary>逻辑块 · ${m.blocks.length}</summary>${m.blocks.map(b=>`<p>L${b.line} <code>${esc(b.text)}</code></p>`).join('')}</details>
 ${m.proposal?'<h3>待核对的 Agent 建议</h3><pre>'+esc(JSON.stringify(m.proposal,null,2))+'</pre>':''}
 <h3>审核说明</h3>
 ${m.review?'<p>上次确认人 '+esc(m.review.actor)+' · '+esc(m.review.time)+'</p>':''}
 <textarea id="note" placeholder="说明业务规则、输入输出或存在的限制">${esc(m.review?.note||'')}</textarea>
 <p>本次确认只对应当前定义和依赖修订。审核说明会保存在基线中。</p>`,reviewControls('approveMacro','确认宏定义'))
}
function reviewControls(action,label){
 return `<input class="actor" placeholder="审核人姓名" aria-label="签名" value="${esc(actor)}">${B('close','取消')+B(action,label,'main')}`
}
function outputs(){
 const live=!published
 const data=published||{report:X.report,standardized:R.standardized,steps:R.steps}
 const {report,standardized,steps}=data
 const isCode=stage===4
 const open=todo().length
 const id=live?'草稿 · '+X.preview.slice(0,8):'已校验基线 · '+published.manifest.baseline_id
 const alerts=live?R.issues:published.review.issues
 const summary=alerts.length+report.warnings.length
 app.innerHTML=header()+`<main class="content results">
 <div class="intro"><div class="grow"><div class="row"><h1>${stages[stage-1]}</h1>${pill(id,live?'':'ok')}</div>
 <p class="muted">${esc(C)} · ${D.order.length} 个脚本 · ${steps.length} 个加工步骤 · ${report.attributes.length} 个目标字段 · 未运行 SAS</p></div>
 ${live?B('stage','返回 DAG','',3)+B('rebuild','重新生成代码和血缘',''):B('back','查看基线','')}
 ${isCode?B('download','下载 SAS','')+B('stage','查看字段血缘 →','main',5):B('stage','查看标准化 SAS','',4)+B('download','下载血缘 JSON','')+B('stage','发现属性','main',6)}</div>
 ${summary?`<div class="analysisAlert"><details><summary>${live&&open?open+' 项待处理，草稿结果可能不完整':'分析提示'} · 展开查看</summary>
 ${alerts.map(q=>'<p>'+esc(q.message)+' '+esc(q.reason)+'</p>').join('')}
 ${report.warnings.map(t=>'<p>'+esc(t)+'</p>').join('')}</details>${live&&open?B('fix','回到 DAG 处理',''):''}</div>`:''}
 ${isCode?sourceView(standardized):'<div id="fieldGraph"></div>'}</main>`
 if(!isCode){
 const all=report.attributes
 const old=all.findIndex(a=>fieldId(a)===fieldKey)
 const first=old>=0?old:Math.max(0,all.findIndex(a=>a.table==='WRK.CLEAN'&&a.field.endsWith('_WAN')))
 if(fieldKey&&old<0)notify('原目标字段不在当前结果中，已重新选择')
 fieldKey=all.length?fieldId(all[first]):''
 drawFieldGraph($('#fieldGraph'),report,steps,first,a=>{fieldKey=fieldId(a)},live,live?R:published.dag)
 }
}
function sourceView(standardized){
 const start=new Map()
 R.mapping.forEach(m=>{if(!start.has(m.node))start.set(m.node,m.standardized_line)})
 const lines=standardized.split('\n')
 if(lines.at(-1)==='')lines.pop()
 return `<div class="sourceView"><aside><h3>执行顺序</h3>
 ${D.order.map((path,i)=>B('jump',`<small>${String(i+1).padStart(2,'0')}</small><span class="cut">${esc(basename(path))}</span>`,'plain',start.get(i)||1)).join('')}
 </aside><div class="sasText" tabindex="0">${lines.map((line,i)=>{
 const m=R.mapping[i]
 const pos=line.indexOf('/*')
 return `<div id="line${i+1}" class="${line.startsWith('/* =====')?'fileLine':''}" title="${esc(m?m.path+' · L'+m.line:'')}"><small>${i+1}</small><code>${pos<0?esc(line):esc(line.slice(0,pos))+'<span>'+esc(line.slice(pos))+'</span>'}</code></div>`
 }).join('')}</div></div>`
}
function download(){
 const sas=stage===4,data=published||{standardized:R.standardized,report:X.report}
 const content=sas?data.standardized:JSON.stringify({...data.report,campaign:C,baseline:published?.manifest.baseline_id||null,issues:published?published.review.issues:R.issues,execution_verified:false},null,2)
 const link=document.createElement('a')
 link.href=URL.createObjectURL(new Blob([content],{type:sas?'text/plain;charset=utf-8':'application/json'}))
 link.download=C+'_'+(published?published.manifest.baseline_id:'draft_'+X.preview.slice(0,8))+(sas?'_standardized.sas':'_lineage.json')
 link.click();setTimeout(()=>URL.revokeObjectURL(link.href),1000)
}
function applyInspection(x,reset){
 resetKnowledge()
 if(!x.report)throw Error('请使用最新版 Python 入口重新启动工作台')
 X=x;D=x.draft;R=x.result;published=null
 X.latest=new Map()
 for(const file of X.files){
 if(file.obsolete)continue
 for(const {status,rank} of file.logs){
 const last=X.latest.get(file.group)
 if(status==='SUCCESS'&&(!last||rank[0]>last[0]||(rank[0]===last[0]&&rank[1]>last[1])))X.latest.set(file.group,rank)
 }
 }
 if(reset){cleanDraft=JSON.stringify(D);undo=[];redo=[];drawer='';highlight='';dirty=false;selected=Math.max(0,R.issues[0]?.node||0)}
 dirty=JSON.stringify(D)!==cleanDraft
}
async function inspect(draft,reset=false){
 const x=await api('inspect',{draft})
 if(!reset&&X&&x.ticket!==X.ticket)throw Error('工作区已变化。请重新扫描，再编辑新草稿。')
 applyInspection(x,reset);dialog.close()
}
async function edit(fn){
 const d=structuredClone(D),old=D
 fn(d)
 await inspect(d)
 undo.push(old);redo=[]
 if(stage===3)render()
 else show(stage)
}
function group(i){return X.files.find(x=>x.path===D.order[i])}
function choices(i){return X.files.filter(x=>x.group===group(i)?.group&&x.path!==D.order[i])}
function problems(i){return R.issues.filter(q=>!q.reason&&(q.node===i||R.variables.find(v=>v.id===q.id)?.nodes.includes(i)))}
function nodeLabel(i){return basename(D.order[i]||'')}
function graph(){
 if(!D.order.length)return '<div class="empty">从文件列表添加脚本</div>'
 const hit=drawer==='vars'&&R.variables.find(v=>v.id===highlight)
 const groups=executionLayers(R.nodes,R.edges)
 const ranks=[]
 groups.forEach((ids,level)=>ids.forEach(i=>{ranks[i]=level}))
 const w=208,h=60,dx=232,dy=103,cols=Math.max(...groups.map(g=>g.length))
 const W=dx*cols+20,H=dy*groups.length+12
 const pts=ranks.map((r,i)=>({x:(W-(groups[r].length-1)*dx)/2+groups[r].indexOf(i)*dx,y:18+r*dy}))
 const edges=new Map()
 R.edges.forEach(e=>{
 const key=e.src+'-'+e.dst
 if(!edges.has(key))edges.set(key,[])
 edges.get(key).push(e)
 })
 const svg=[...edges.values()].map(es=>{
 const e=es[0],a=pts[e.src],b=pts[e.dst],bad=e.src>e.dst,hi=e.src===selected||e.dst===selected
 let path=`M${a.x} ${a.y+h} V${a.y+h+20} H${b.x} V${b.y-5}`
 if(Math.abs(b.y-a.y)>dy||bad){
 const x=a.x<W/2?5:W-5
 path=`M${a.x} ${a.y+h} V${a.y+h+12} H${x} V${b.y-12} H${b.x} V${b.y-4}`
 }
 return `<path d="${path}" fill="none" stroke="${bad?'#ca3c51':hi?'#766bed':'#a5b3c9'}" stroke-width="${hi?2:1.3}" marker-end="url(#arr)"><title>${esc(es.map(x=>x.kind+' · '+x.label).join(' · '))}</title></path>`
 }).join('')
 return `<div class="graph" style="width:${W*zoom}px;height:${H*zoom}px"><div style="position:absolute;transform:scale(${zoom});transform-origin:0 0;width:${W}px;height:${H}px"><svg width="${W}" height="${H}"><defs><marker id="arr" viewBox="0 0 10 10" refX="6" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M0 0L10 5L0 10Z" fill="#8492b3"/></marker></defs>${svg}</svg>
 ${pts.map(({x,y},i)=>`<button class="node ${i===selected?'sel':''} ${hit?hit.nodes.includes(i)?'hit':'dim':''}" style="left:${x-w/2}px;top:${y}px;width:${w}px;height:${h}px" data-click="node" data-id="${i}" title="${esc(D.order[i])}">
 <span class="tile ${R.nodes[i].stage}">${String(i+1).padStart(2,'0')}</span><span class="grow"><b class="cut">${esc(nodeLabel(i))}</b>
 <small class="cut">${choices(i).length?choices(i).length+' 个候选 ▾':esc(R.nodes[i].outputs[0]||R.nodes[i].stage)}</small></span>${problems(i).length?'<i class="dot"></i>':''}</button>`).join('')}</div></div>`
}
function orderList(){
 return grid(['顺序','执行脚本','输出','调整'],R.nodes.map((n,i)=>row([i+1,B('node',esc(nodeLabel(i)),'link',i)+(problems(i).length?pill('待处理','warn'):''),chips(n.outputs),B('up','↑','',i,!i)+B('down','↓','',i,i===R.nodes.length-1)],i===selected?'on':'')))
}
function files(){
 const rest=X.files.filter(f=>!D.order.includes(f.path))
 return `<h3 class="row">执行文件 ${pill(D.order.length)}<span class="grow"></span>${B('files','关闭','plain narrow')}</h3><input type="search" id="find" placeholder="搜索 SAS 文件">
 ${D.order.map((k,i)=>B('select',`<span class="count">${String(i+1).padStart(2,'0')}</span><span class="cut">${esc(basename(k))}</span>${problems(i).length?'<i class="dot"></i>':''}`,i===selected?'on plain':'plain',i)).join('')}
 <details open><summary>候选与已排除 · ${rest.length}</summary>${rest.map(f=>B('add','＋ <span class="cut">'+esc(basename(f.path))+'</span>'+(f.obsolete?pill('旧'):' '),'plain',f.path)).join('')}</details>`
}

function input(v){
 return `<form class="inline" data-var="${esc(v.id)}"><input aria-label="${esc(v.name)}" required placeholder="输入分析值" value="${esc(v.value)}"><button class="main mini">应用</button></form>`
}
function varName(v){
 let group=R.variables.filter(x=>x.name===v.name)
 return '&'+v.name+'.'+(group.length>1?' @'+(group.indexOf(v)+1):'')
}
function inspector(){
 const n=R.nodes[selected],f=group(selected)
 if(!n)return ''
 const vars=R.variables.filter(v=>v.direct_nodes.includes(selected))
 const edges=R.edges.filter(e=>[e.src,e.dst].includes(selected))
 return `<section><div class="row"><h2 class="grow">${esc(nodeLabel(selected))}</h2>${problems(selected).length?pill('待处理','warn'):pill('已就绪','ok')}</div>
 <p class="path">${esc(f.path)}</p>
 <div class="row">${B('source','查看源码','',n.path)}${choices(selected).length?B('choose','切换版本','',selected):''}${B('remove','移出','plain',selected)}</div></section>
 <section><h3>版本证据</h3><p>${pill(evidence(f))} <small>${esc(f.modified)}</small></p>
 ${f.logs.map(l=>B('source',esc(l.run)+' · '+esc(l.status),'link',l.path)).join(' ')||'<small>未匹配日志</small>'}</section>
 <section><div class="row"><h3 class="grow">脚本宏变量</h3>${B('panel','全部变量 ↗','link','vars')}</div>
 ${vars.map(v=>`<div class="item ${v.value==null?'warn':''}"><div class="row">${B('locate',esc(varName(v)),'link',v.id)}<span class="grow"></span>${pill(v.source)}</div>
 ${v.value==null?input(v):'<code>'+esc(v.value)+'</code>'} ${B('var',v.nodes.length+' 个脚本 · 详情','link',v.id)}</div>`).join('')||'<small>当前脚本未引用变量</small>'}
 ${R.invocations.filter(x=>x.node===selected).map(x=>x.definition?B('macro','%'+esc(x.name)+' ↗','link',x.definition):pill('%'+x.name,'warn')).join('')}</section>
 <section><h3>输入</h3>${chips(n.inputs)}<h3>输出</h3>${chips(n.outputs)}</section>
 <section><h3>依赖及顺序</h3>${edges.map(e=>`<p>${pill(e.kind)} ${B('select',(e.dst===selected?'← ':'→ ')+esc(nodeLabel(e.dst===selected?e.src:e.dst)),'link',e.dst===selected?e.src:e.dst)}<br><small>${esc(e.label)}</small></p>`).join('')||'<small>无已确认依赖</small>'}
 ${B('constraint','指定额外先后关系','link')}</section>`
}
const tabs=[['issues','待处理'],['vars','宏变量'],['io','输入输出'],['refs','公共资源'],['changes','草稿变更']]
function panel(){
 if(!drawer)return ''
 const v=R.variables.find(x=>x.id===highlight)
 const head=`<div class="dock"><h3>${tabs.find(x=>x[0]===drawer)[1]}</h3><div class="grow"></div>${drawer==='vars'?`<input id="vq" placeholder="搜索变量或脚本"><label><input id="pending" type="checkbox" ${pending?'checked':''}> 仅待处理</label>`:''}${B('panel','关闭','plain',drawer)}</div>`
 if(drawer==='vars')return head+(v?`<div class="issue"><b>${esc(varName(v))}</b>影响 ${v.nodes.length} 个脚本 ${v.nodes.map(i=>B('select',esc(nodeLabel(i)),'link',i)).join('')}${B('locate','取消高亮','link','')}</div>`:'')+grid(['变量','当前分析值','取值依据','影响范围',''],R.variables.filter(v=>v.nodes.length&&(!pending||v.value==null)).map(v=>row([
 B('locate',esc(varName(v)),'link mono',v.id),v.value==null?input(v):B('var','<code>'+esc(v.value)+'</code> ✎','link',v.id),pill(v.source,v.value==null?'warn':'')+' '+esc(v.path?basename(v.path):''),B('locate',v.nodes.length+' 个脚本','link',v.id),B('var','详情 ›','plain',v.id)],v===R.variables.find(x=>x.id===highlight)?'on':'')))
 if(drawer==='issues')return head+(R.issues.map(q=>`<div class="issue">${pill(q.block?'阻断':q.reason?'已记录':'待核对',q.block?'bad':q.reason?'ok':'warn')}
 ${B('select',esc(nodeLabel(q.node)),'link',q.node)}<span class="grow">${esc(q.message)} <small>${esc(q.reason)}</small></span>
 ${R.variables.some(v=>v.id===q.id)?B('var','补充取值','',q.id):''}
 ${q.message.startsWith('请核对外部输入 ')?B('external','确认上批输入','',q.message.split(' ').at(-1)):''}
 ${q.message.includes('公共宏尚未复核')?B('macro','审核宏','',R.invocations.find(i=>i.node===q.node&&q.message.endsWith('%'+i.name))?.definition):''}
 ${q.block?'':B('accept',q.reason?'撤回理由':'登记缺口','plain',q.review_key)}</div>`).join('')||'<p class="pad">已处理所有问题。</p>')
 if(drawer==='io')return head+grid(['执行脚本','输入','输出'],R.nodes.map(n=>row([B('select',esc(nodeLabel(n.id)),'link',n.id),chips(n.inputs),chips(n.outputs)])))
 if(drawer==='refs')return head+grid(['引用位置','Include','实际文件',''],R.includes.map((r,i)=>row([esc(basename(r.path))+' L'+r.line,esc(r.target),r.resolved?B('source',esc(r.resolved),'link',r.resolved):pill('缺失','warn'),B('bind','指定资源','',i)])))+grid(['宏','调用点','输入或表达式','输出'],R.invocations.map(m=>row([m.definition?B('macro','%'+esc(m.name),'link',m.definition):esc(m.name),esc(m.path)+' L'+m.line,esc(m.expression)||chips(m.inputs),chips(m.outputs)])))
 return head+'<pre>'+esc(JSON.stringify({order:D.order,values:D.manual,external:D.external,accepted:D.accepted,resources:D.resources,constraints:D.constraints},null,2))+'</pre>'
}
function render(){
 selected=Math.max(0,Math.min(selected,D.order.length-1))
 const canvas=$('.canvas'),prev=[canvas?.scrollLeft||0,canvas?.scrollTop||0,$('.drawer')?.scrollTop||0,$('.files')?.scrollTop||0]
 const issues=todo(),missing=R.variables.filter(v=>v.nodes.length&&v.value==null)
 app.className='review'
 const snaps=[...new Set(X.files.map(f=>f.snapshot).filter(Boolean))]
 app.innerHTML=header()+`<div class="toolbar">
 ${B('files','文件','plain narrow')+B('intake-tree','目录视图')+B('intake-schema','表结构')}
 ${B('mode','执行 DAG',list?'plain':'on','dag')+B('mode','执行列表',list?'on':'plain','list')}
 ${list?'':B('scale','−','plain','-1')+B('scale',Math.round(zoom*100)+'%','plain','0')+B('scale','＋','plain','1')}
 <span class="grow"></span>
 ${snaps.length?`<label>代码快照 <select id="snapshot">${option('',D.snapshot,'根目录')+options(snaps,D.snapshot)}</select></label>`:''}
 <label>参考运行 <select id="run">${option('',D.run,'无日志')+options(X.runs,D.run)}</select></label>
 ${B('undo','撤销','plain','',!undo.length)+B('redo','重做','plain','',!redo.length)+B('preview','查看标准化 SAS →','main optional')}
 </div>
 <div class="workspace"><aside class="files">${files()}</aside><div class="canvas ${list?'list':''}">${list?orderList():graph()}</div><aside class="inspect">${inspector()}</aside><div class="drawer">${panel()}</div></div>
 <footer>${tabs.map(([k,t])=>B('panel',t+(['vars','issues'].includes(k)?' '+pill(k==='vars'?missing.length:issues.length, (k==='vars'?missing:issues).length?'warn':'ok'):''),drawer===k?'on':'plain',k)).join('')}
 <span class="grow"></span><small class="optional">点击节点查看依赖类型　${D.order.length} 个节点</small></footer>`
 $('.canvas').scrollTo(prev[0],prev[1]);$('.drawer').scrollTop=prev[2];$('.files').scrollTop=prev[3]
}
function center(i){
 const el=$('.canvas [data-id="'+i+'"][data-click="node"]')
 el?.scrollIntoView({block:'nearest',inline:'nearest'})
}
async function openBaseline(id){
 const [c,version]=JSON.parse(id)
 base=await api('baseline',{campaign:c,version})
 showBaseline()
}
function showBaseline(q=''){
 let m=base.manifest,r=base.report
 modal(m.campaign_id+' · '+m.baseline_id+' · 已校验',`<p>${esc(m.actor)} · ${esc(m.created)} · ${pill(m.coverage)} · 未执行 SAS</p>
 <p class="path">${esc(project.root)}/output/${esc(m.campaign_id)}/${esc(m.baseline_id)}/</p>
 <div class="row">${B('baselineCode','标准化代码','')+B('fieldGraph','字段血缘图','main')+B('fork','派生可编辑草稿','')}</div>
 <details><summary>表级血缘与执行步骤</summary>${grid(['脚本','输入版本','步骤','输出版本'],base.steps.map(s=>row([esc(s.path),chips(s.reads.map(x=>x.id)),B('step',s.id,'link',s.id),chips(s.writes.map(x=>x.id))])))}</details>
 <details><summary>静态分析提示 · ${r.warnings.length}</summary>${r.warnings.map(t=>'<p>'+esc(t)+'</p>').join('')}</details>
 <h3>字段血缘与 Attribute 候选</h3><input id="attr" placeholder="筛选目标表或字段">
 ${grid(['目标表','字段','加工表达式','来源字段',''],r.attributes.map((a,i)=>row([esc(a.version),esc(a.field),'<code>'+esc(a.expression)+'</code>',chips(a.depends.map(d=>(d.table||'?')+'.'+d.field)),B('fieldGraph','血缘图','link',i)+B('trace','反向追溯','link',i)],'attribute')))}`,'',true)
}
function code(text,line,other){
 const diff=other?new Set(other.split('\n')):null
 return '<pre>'+text.split('\n').map((l,j)=>{
 let t=String(j+1).padStart(4)+'  '+esc(l)
 return j+1===line||diff&&!diff.has(l)?'<mark>'+t+'</mark>':t
 }).join('\n')+'</pre>'
}

async function act(a,id){
 const i=Number(id)
 if(a.startsWith('intake-'))return intakeAction(a.slice(7),id)
 if(a.startsWith('k-'))return knowledgeAction(a,id)
 switch(a){
 case 'gt':return openGround(false)
 case 'stage':
 if(stage===5&&i===6){if(kmode!==(published?'published':'draft'))resetKnowledge();kc=C;kp[6]='';kstage=0}
 return show(i)
 case 'toNode':selected=i;drawer='';list=false;show(3);return
 case 'pickCampaign':return openCampaign(id,1)
 case 'harness':return resumeHelp()
 case 'history':{
 const p=await api('project')
 project.history=p.history
 return modal('审批记录',grid(['时间','审核人','操作','对象',''],project.history.map((h,j)=>row([esc(h.time),esc(h.actor),esc(({approveMacro:'确认宏',publish:'确认基线',save:'保存草稿',knowledge:'知识审核',reference:'导入参考目录',submit:'提交至 AMP 本机收件箱'})[h.action]),esc(h.subject),B('historyItem','查看记录','link',j)]))),'',true)
 }
 case 'refresh':return home()
 case 'jump':{
 const line=$('#line'+i)
 if(line){$('.sasText .chosen')?.classList.remove('chosen');line.classList.add('chosen');line.scrollIntoView({block:'nearest'})}
 return
 }
 case 'download':return download()
 case 'rebuild':await inspect(D);show(stage);notify('已按当前草稿重新生成标准化 SAS 和字段血缘');return
 case 'help':return modal('工作区目录',help())
 case 'historyItem':return modal('审核记录','<pre>'+esc(JSON.stringify(project.history[i],null,2))+'</pre>')
 case 'open':return openCampaign(id,3)
 case 'files':$('.files').classList.toggle('open');return
 case 'macro':return macro(id)
 case 'approveMacro':{
 const note=$('#note').value
 await api(a,{ticket:X?.ticket||project.ticket,id:profile.id,note,actor})
 dialog.close()
 project=await api('project')
 if(X)applyInspection(await api('inspect',{draft:D}),false)
 show(stage)
 notify('宏定义已确认');return
 }
 case 'select':case 'node':selected=i;render();center(i);if(a==='node'&&choices(i).length)return act('choose',id);return
 case 'mode':list=id==='list';render();center(selected);return
 case 'scale':zoom=i?Math.max(.35,Math.min(1.6,zoom+i*.1)):1;render();center(selected);return
 case 'panel':drawer=drawer===id?'':id;if(drawer!=='vars')highlight='';render();return
 case 'source':case 'log':{
 let [path,line]=a==='log'?JSON.parse(id):[id,0]
 const text=await api('source',{path});modal(path,code(text,line),'',true);$('mark')?.scrollIntoView({block:'center'});return
 }
 case 'choose':{
 selected=i
 return modal('切换脚本版本',`<p class="path">${esc(D.order[i])}</p>${choices(i).map(f=>`<div class="item"><b>${esc(f.path)}</b><p>${pill(evidence(f))} ${esc(f.modified)} ${f.obsolete?pill('旧版本','warn'):''}</p>
 ${B('compare','对比源码','',f.path)} ${B('replace','使用该版本','main',f.path)}</div>`).join('')}`)
 }
 case 'compare':{
 const [x,y]=await Promise.all([D.order[selected],id].map(path=>api('source',{path})))
 return modal('候选差异',`<div class="two"><div>${esc(nodeLabel(selected))}${code(x,0,y)}</div><div>${esc(basename(id))}${code(y,0,x)}</div></div>`,B('replace','替换当前节点','main',id),true)
 }
 case 'replace':return edit(d=>{
 const previous=d.order[selected]
 d.order[selected]=id
 if(!d.order.includes(previous))d.constraints=d.constraints.map(pair=>pair.map(path=>path===previous?id:path))
 })
 case 'add':return modal('加入执行列表',`<p>${esc(id)}</p><label>插入位置 <select id="pos">${D.order.map((x,j)=>option(j,selected,basename(x)+' 之前')).join('')}${option(D.order.length,selected,'末尾')}</select></label>`,B('insert','确认加入','main',id))
 case 'insert':selected=Number($('#pos').value);return edit(d=>d.order.splice(selected,0,id))
 case 'remove':return edit(d=>{
 const [removed]=d.order.splice(i,1)
 if(!d.order.includes(removed))d.constraints=d.constraints.filter(pair=>!pair.includes(removed))
 })
 case 'up':case 'down':selected=i+(a==='up'?-1:1);await edit(d=>d.order.splice(selected,0,d.order.splice(i,1)[0]));center(selected);return
 case 'undo':case 'redo':{
 let from=a==='undo'?undo:redo,to=from===undo?redo:undo,old=D
 if(from.length){await inspect(from.at(-1));from.pop();to.push(old);render()}return
 }
 case 'locate':stage=3;view='review';highlight=id;drawer='vars';if(id)selected=R.variables.find(x=>x.id===id).nodes[0];render();center(selected);$('.drawer tr.on')?.scrollIntoView({block:'nearest'});return
 case 'var':{
 const v=R.variables.find(x=>x.id===id)
 return modal(varName(v)+' · 本批次分析值',`<p>${pill(v.source)} ${esc(D.run)}</p>
 ${v.path?B('log',esc(v.path)+' · L'+v.line,'link',JSON.stringify([v.path,v.line])):''}
 <pre>${esc(v.expression||'Session 入口变量')}</pre>
 ${v.logs.map(l=>`<div class="row">${B('log',esc(l.path)+' · L'+l.line,'link',JSON.stringify([l.path,l.line]))}<code>${esc(l.value)}</code>${B('pick','选用','',l.value)}</div>`).join('')}
 <h3>影响脚本</h3>${chips(v.nodes.map(nodeLabel))}
 <h3>应用到本次绑定</h3>${input(v)}
 <p class="muted">仅改变当前批次的分析值，执行版仍保留原始赋值。</p>`,B('locate','定位脚本','',id)+(id in D.manual?B('clear','恢复自动取值','',id):''))
 }
 case 'pick':$('dialog input').value=id;return
 case 'clear':return edit(d=>delete d.manual[id])
 case 'external':return edit(d=>d.external.push(id))
 case 'accept':if(D.accepted[id])return edit(d=>delete d.accepted[id]);return modal('登记分析缺口',`<p>${esc(R.issues.find(x=>x.review_key===id).message)}</p><p>相关血缘将标记为不完整。请说明影响及接受依据。</p><textarea id="reason"></textarea>`,B('reason','保存理由','main',id))
 case 'reason':return edit(d=>d.accepted[id]=$('#reason').value.trim())
 case 'bind':return modal('绑定 Include',`<p>${esc(R.includes[i].target)}</p><select id="bind">${options(X.resources,R.includes[i].resolved)}</select>`,B('doBind','本 Campaign 使用','main',id))
 case 'doBind':return edit(d=>d.resources[R.includes[i].target.replaceAll('\\','/').toLowerCase()]=$('#bind').value)
 case 'constraint':return modal('提交顺序约束',`<p>${esc(nodeLabel(selected))} 必须早于</p><select id="after">${options(D.order.filter(x=>x!==D.order[selected]))}</select>${D.constraints.map((t,j)=>'<p>'+esc(t.join(' → '))+' '+B('rmOrder','移除','link',j)+'</p>').join('')}`,B('order','添加','main'))
 case 'order':return edit(d=>d.constraints.push([D.order[selected],$('#after').value]))
 case 'rmOrder':return edit(d=>d.constraints.splice(i,1))
 case 'preview':return show(4)
 case 'save':case 'publish':{
 let z=await api(a,{ticket:X.ticket,actor,draft:D,preview:X.preview})
 dirty=false
 project=await api('project')
 if(a==='publish'){
 dialog.close()
 base=await api('baseline',{version:z.version})
 resetKnowledge();published=base;X.ticket=project.ticket;cleanDraft=JSON.stringify(D);undo=[];redo=[]
 show(4);notify('已发布并校验 '+z.version);resumeHelp(z.version)
 }else{await inspect(D,true);show(stage);notify('已保存草稿')}
 return
 }
 case 'confirm':{
 const unresolved=todo()
 return modal('确认分析基线 · '+C,`<p>${D.order.length} 个提交实例 · ${R.resources.length} 个引用资源 · ${esc(D.run)}</p>
 <p>${D.order.map(k=>esc(basename(k))).join(' → ')}</p>
 <details open><summary>分析变量</summary>${chips(R.variables.filter(v=>v.nodes.length).map(v=>varName(v)+' = '+(v.value??'待定')))}</details>
 <details><summary>固定资源与输入</summary>${chips(R.resources)}${chips(R.inputs.map(x=>x.table))}</details>
 ${R.issues.map(q=>`<p>${pill(q.reason?'已记录':q.block?'阻断':'待核对',q.reason?'ok':'warn')} ${esc(q.message)} ${esc(q.reason)}</p>`).join('')}
 <p class="notice warn">确认后生成只读基线和静态分析产物。不会运行 SAS，执行等价性未经验证。</p>`,unresolved.length?B('fix','处理 '+unresolved.length+' 个问题','main'):reviewControls('publish','确认并发布'))
 }
 case 'fix':dialog.close();drawer='issues';show(3);return
 case 'base':return openBaseline(id)
 case 'baselineCode':return modal('已冻结的标准化分析版',code(base.standardized),B('back','返回基线',''),true)
 case 'step':return modal(id,code(base.steps.find(x=>x.id===id).original),B('back','返回基线',''))
 case 'back':return showBaseline()
 case 'fork':{
 if(dirty&&!confirm('派生草稿会放弃当前未保存的修改。继续吗？'))return
 const c=base.manifest.campaign_id
 const x=await api('inspect',{campaign:c,draft:base.review.selection})
 clearSession();C=c;applyInspection(x,true);cleanDraft='';dirty=true;dialog.close();show(3);return
 }
 case 'fieldGraph':{
 const fields=base.report.attributes
 const first=id===''?Math.max(0,fields.findIndex(x=>x.table==='WRK.CLEAN'&&x.field.endsWith('_WAN'))):i
 modal('字段血缘图 · '+base.manifest.baseline_id,'<div id="fieldGraph"></div>',B('back','返回基线',''),true)
 drawFieldGraph($('#fieldGraph'),base.report,base.steps,first,null,false,base.dag);return
 }
 case 'trace':{
 let m=base.manifest,t=base.report.attributes[i]
 let chain=await api('baseline',{campaign:m.campaign_id,version:m.baseline_id,table:t.version,field:t.field,step:t.step})
 return modal(t.table+'.'+t.field+' · 来源及加工逻辑',chain.map(s=>`<h3>${pill(s.step)} ${esc(s.version+'.'+s.field)} ← ${esc(s.expression)}</h3>
 <p>${chips(s.depends.map(d=>(d.version||'?')+'.'+d.field))}</p>
 ${s.conditions.map(c=>`<p><code>${esc(c.kind+' '+c.expression)}</code></p>`).join('')}
 <div class="path">${esc(s.path)} · L${s.line}</div>${code(s.original)}`).join(''),B('back','返回基线',''),true)
 }
 case 'close':dialog.close();return
 }
}
async function safe(fn){
 if(busy)return
 busy=true
 try{await fn()}catch(e){
  if(e instanceof TypeError||e instanceof ReferenceError||e instanceof SyntaxError){
   const f=String(e.stack||'').match(/\/([a-z]+\.js):(\d+)/)
   api('clientError',{script:f?.[1],line:Number(f?.[2])}).catch(()=>{})
  }
  if(!project&&!app.innerHTML)app.innerHTML='<main class="content"><h2>工作台启动失败</h2><p>'+esc(e.message)+'</p>'+B('intake-diagnostics','诊断日志')+'</main>'
  notify(e.message)
 }finally{busy=false}
}
document.addEventListener('click',e=>{
 const b=e.target.closest('button[data-click]');if(!b)return
 if(dialog.open&&['locate','select'].includes(b.dataset.click))dialog.close()
 safe(()=>act(b.dataset.click,b.dataset.id))
})
document.addEventListener('submit',e=>{
 e.preventDefault();const k=e.target.dataset.var
 if(k)safe(()=>edit(d=>{d.manual[k]=e.target.querySelector('input').value.trim();highlight=drawer==='vars'?k:'';pending=false}))
})
document.addEventListener('input',e=>{
 const el=e.target,q=String(el.value??'').toLowerCase()
 if(el.matches('.actor')){actor=el.value.trim();localStorage.setItem('cak.actor',actor);document.querySelectorAll('.actor').forEach(x=>{if(x!==el)x.value=actor})}
 if(el.matches('.queue'))queue(q)
 if(el.id==='vq')document.querySelectorAll('.drawer tbody tr').forEach((tr,j)=>{const v=R.variables.filter(v=>v.nodes.length&&(!pending||v.value==null))[j];tr.hidden=v&&![v.name,...v.nodes.map(nodeLabel)].join(' ').toLowerCase().includes(q)})
 if(el.id==='find'||el.id==='attr')document.querySelectorAll(el.id==='find'?'.files button[data-id]:not(.narrow)':'tr.attribute').forEach(x=>x.hidden=!x.textContent.toLowerCase().includes(q))
})
document.addEventListener('change',e=>safe(async()=>{
 const el=e.target
 if(el.id==='pending'){pending=el.checked;render()}
 if(el.id==='run')await edit(d=>{d.run=el.value;d.accepted={}})
 if(el.id==='snapshot'){
 const d=await api('recommend',{snapshot:el.value})
 if(confirm('使用整套推荐文件？当前选择可撤销。\n'+d.order.map(basename).join('\n')))await edit(x=>Object.assign(x,d))
 else render()
 }
}))
window.addEventListener('beforeunload',e=>{if(dirty){e.preventDefault();e.returnValue=''}})
safe(()=>home())


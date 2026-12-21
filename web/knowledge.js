'use strict'
// Knowledge review is separate from the execution draft, with a shared revision ticket.
let K, kmode='', kc='', kp={}, kmembers, kdata=[], kactive, kstage, kquery='', kfilter=''
const labelK={Source:'源属性',Derived:'派生属性',Flag:'业务标识',Campaign:'营销执行',Identifier:'业务键',Technical:'技术字段',
 Explicit:'显式',Intermediate:'中间',Implicit:'隐含',Customer:'客户',Account:'账户',Contract:'合同',Card:'银行卡',Household:'家庭',Product:'产品',Composite:'复合主体',Unknown:'未确定',Population:'全体',
 Scope:'属性范围',Calculation:'计算',Eligibility:'客群筛选',Execution:'营销执行',Runtime:'运行参数',Attribute:'实例参数',Fixed:'固定值',link:'关联已有属性',new:'建议新建',reject:'排除候选',defer:'待核对'}
const kl=s=>labelK[s]||s
const ko=(keys,value)=>keys.map(k=>option(k,value,kl(k))).join('')
function resetKnowledge(){K=null;kc='';kp={};kmode='';kstage=0;kquery=kfilter=''}
function requestK(){return {mode:kmode,draft:kmode==='draft'?D:undefined}}
const kState=a=>a.review?a.review.confirmed?'已确认':'已存建议':'未审核'
const kReview=a=>pill(kState(a),a.review?.confirmed?'ok':a.review?'warn':'')
const kkeys=a=>esc(a.keys.join(' × ')||'待核实')
const kParams=values=>Object.entries(values).map(([k,v])=>k+' = '+v).join(' · ')||'无实例参数'
const kValue=x=>'<code>'+esc(x)+'</code>'
function kFromField(all,group){
 if(!fieldKey)return all.find(a=>a.field==='METRIC_WAN'&&a.version===group?.base)?.id
 const report=published?.report||X.report
 const candidates=new Map(all.map(a=>[fieldId(a),a]))
 const index=new Map(report.attributes.map(a=>[fieldId(a),a]))
 let id=fieldKey
 const seen=new Set()
 while(id&&!seen.has(id)){
  seen.add(id)
  const item=candidates.get(id)
  if(item){
   if(id!==fieldKey)notify('透传字段已归入 '+item.version+'.'+item.field)
   return item.id
  }
  const a=index.get(id)
  if(!a||a.depends.length!==1||!/^(?:\w+\.)?\w+$/.test(a.expression.trim()))break
  id=fieldId(a.depends[0])
 }
 notify('此字段未单独列为候选，当前展示候选清单。')
}
async function knowledgeView(){
 if(!kmode)kmode=published?'published':'draft'
 if(!kc)kc=C
 if(!K){
  app.innerHTML=header()+'<main class="content"><h2>正在比对项目中的字段来源与计算规则…</h2><p class="muted">仅做本机静态分析</p></main>'
  try{
   const result=await api('discover',requestK())
   if(result.ticket!==X.ticket)throw Error('文件或审核版本已变动，请返回第一步重新扫描。')
   K=result
  }catch(e){
   app.innerHTML=header()+'<main class="content"><p>'+esc(e.message)+'</p>'+B('k-refresh','重试','main')+'</main>';return
  }
  kmembers=new Map(Object.values(K.campaigns).flatMap(d=>d.candidates).map(a=>[a.id,a]))
 }
 if(kstage!==stage){kquery=kfilter='';kstage=stage}
 if(stage===9)return deliveryView()
 const is3=stage===6,is4=stage===7
 const group=K.campaigns[kc]
 const all=is3?(group?.candidates||[]):is4?K.templates:K.instances
 const flags=is3?['保留','折叠','Source','Derived','Flag','Implicit','Intermediate']:is4?['跨 Campaign','多实例']:['有候选','无候选']
 const n=Object.keys(K.campaigns).length
 const line=is3?group?group.version+' · '+all.filter(a=>a.keep).length+' 项保留，'+all.filter(a=>!a.keep).length+' 项折叠 · '+group.gaps+' 项基线提示':'此范围没有当前 Campaign 的基线':
 is4?n+' 个 Campaign · '+K.templates.length+' 个候选模板 · '+K.instances.length+' 个属性实例':
 K.catalog.length+' 项目录属性 · '+K.mappingCount+' 条字段映射 · '+(K.snapshots.catalog||'')
 app.innerHTML=header()+'<main class="kw"><div class="intro"><div class="grow"><h1>'+stages[stage-1]+'</h1><p class="muted">'+esc(line)+'</p></div>'+
 (is3?'<select id="kCampaign" aria-label="分析 Campaign">'+options([...new Set([C,...Object.keys(K.campaigns)])],kc)+'</select>':'')+
 '<select id="kMode" aria-label="分析版本">'+option('draft',kmode,'项目草稿预览')+option('published',kmode,'最新已发布基线')+'</select>'+
 B('k-about','分析范围','')+(stage===8?B('k-library','参考目录','')+B('stage','知识交付 →','main',9):B('stage',stages[stage]+' →','',stage+1))+'</div>'+
 '<div class="kpanes"><aside class="krail"><div class="kfind"><input type="search" aria-label="搜索属性与来源" placeholder="搜索字段、表或业务名称" id="kQuery" value="'+esc(kquery)+'"><select id="kFilter" aria-label="筛选候选">'+option('',kfilter,'全部')+ko([...flags,'未审核','已存建议','已确认'],kfilter)+'</select></div><div id="kList"></div></aside><section id="kDetail"></section></div></main>'
 kdata=all
 if(is3&&all.length&&!kp[stage]&&kc===C&&kmode===(published?'published':'draft'))kp[stage]=kFromField(all,group)
 $('#kQuery').oninput=e=>{kquery=e.target.value;paintK()}
 $('#kFilter').onchange=e=>{kfilter=e.target.value;paintK()}
 $('#kMode').onchange=e=>safe(async()=>{kmode=e.target.value;K=null;kp={};kstage=0;await knowledgeView()})
 if(is3)$('#kCampaign').onchange=e=>{kc=e.target.value;kstage=0;kp[6]='';knowledgeView()}
 paintK()
 $('.flow [aria-current]')?.scrollIntoView({block:'nearest',inline:'nearest'})
}
function paintK(){
 const list=$('#kList'),q=kquery.trim().toLowerCase()
 let rows=kdata.filter(a=>{
  const filter=[kState(a),a.kind,a.shape,a.keep?'保留':'折叠',a.campaigns?.length>1?'跨 Campaign':'',a.instances?.length>1?'多实例':'',a.matches?.length?'有候选':'无候选']
  return (!kfilter||filter.includes(kfilter))&&(!q||[a.name,a.field,a.id,a.version,a.formula,a.sources,a.logic?.formula,a.campaigns,a.entity,kl(a.kind),a.matches?.map(m=>m.name+' '+m.code),a.members?.map(m=>kmembers.get(m)?.field)].join(' ').toLowerCase().includes(q))
 })
 kactive=rows.find(a=>a.id===kp[stage])||rows[0]
 kp[stage]=kactive?.id
 list.innerHTML=rows.map(a=>{
  const sub=stage===6?kl(a.shape)+' · '+kl(a.kind)+' · '+a.version:stage===7?a.campaigns.length+' 个 Campaign · '+a.instances.length+' 个实例':kParams(a.values)
  const tag=stage===6?a.keep?kl(a.entity):'折叠':stage===7?a.members.length+' 项':a.matches.length+' 个候选'
  return '<button data-click="k-pick" data-id="'+esc(a.id)+'" aria-pressed="'+(a===kactive)+'"><span><b>'+esc(a.name)+'</b><small>'+esc(sub)+(stage!==6&&((a.sources||a.logic?.sources||[]).length)?'<br>'+esc((a.sources||a.logic.sources)[0]):'')+'</small></span><em>'+esc(a.review?kState(a):tag)+'</em></button>'
 }).join('')||'<p class="pad muted">没有符合条件的结果。请调整筛选或检查分析范围。</p>'
 $('#kDetail').innerHTML=kactive?kDetail(kactive):'<div class="pad">当前没有可审核的项目。'+(kmode==='published'?'仅加载校验通过的已发布基线，可切回项目草稿预览。':'')+'</div>'
 $('#kDetail').scrollTop=0
 list.querySelector('[aria-pressed=true]')?.scrollIntoView({block:'nearest'})
}
function kDetail(a){
 const detail=stage===6?kCandidate(a):stage===7?kTemplate(a):kMatch(a)
 const label=stage===6?'分类与粒度':stage===7?'审核模板':'审核匹配'
 return '<div class="ktop row"><div class="grow"><h2>'+esc(a.name)+'</h2><small>'+esc(stage===6?a.version+'.'+a.field:a.id)+'</small></div>'+kReview(a)+B('k-edit',label,'main')+'</div>'+
 (a.review?'<div class="kstamp">'+esc(a.review.actor+' · v'+a.review.version+' · '+a.review.time+'　'+a.review.note)+'</div>':'')+detail
}
function kCandidate(a){
 const d=K.campaigns[a.campaign],g=a.grain
 const sources=a.sources.map(x=>'<code>'+esc(x)+'</code>').join('<br>')||'输入待核对'
 const links=(a.template?B('k-template','查看模板','',a.template):'')+(a.instance?B('k-match','查看匹配','',a.instance):'')
 const evidence=[...new Set(a.steps.concat(a.rules.map(r=>r.step)))]
 return '<div class="kpath"><div><small>上游字段</small><div>'+sources+'</div></div><span>→</span><div><small>取值表达式</small><div>'+kValue(a.formula)+'</div></div></div>'+
 '<div class="row">'+pill(kl(a.kind)) +pill(kl(a.shape))+'<span class="grow"></span>'+B('k-code','原始 SAS · '+evidence.length+' 步','',a.id)+
 (a.shape!=='Implicit'&&a.hasDag?B('k-graph','字段 DAG','',a.id):'')+links+'</div>'+
 (d.schema_warning?'<p class="kwarn">'+esc(d.schema_warning)+'</p>':'')+'<h3>业务主体与统计粒度</h3><p><b>'+esc(kl(a.entity))+'</b>　'+kkeys(a)+'　'+pill(g.unique&&!a.changedGrain?'键有静态依据':'唯一性待核实',g.unique&&!a.changedGrain?'ok':'warn')+'</p><p class="muted">'+esc(g.evidence)+'</p>'+
 '<details><summary>查看沿途的键与粒度变化</summary>'+grid(['表版本','主体','统计键','证据'],Object.entries(d.profiles).filter(([v])=>a.sources.some(s=>s.startsWith(v.split('@')[0]+'.'))||d.writes?.[v]&&a.steps.includes(d.writes[v])||v===d.base).map(([v,p])=>row([esc(v),esc(kl(p.entity)),kkeys(p),esc(p.evidence)])))+'</details>'+
 kRisks(a.risks)+'<h3>候选依据</h3><p>'+pill(a.keep?'保留':'折叠',a.keep?'ok':'')+'　'+a.score+' 分　'+esc(a.reasons.map(([t,n])=>t+' '+(n>0?'+':'')+n).join('，'))+'</p>'+
 '<p class="path">'+esc(a.path)+' · L'+a.line+' · '+a.step+'</p>'+
 '<h3>影响计算和客群的条件</h3>'+grid(['步骤','用途','表达式'],a.rules.map(r=>row([esc(r.step),pill(kl(r.role),r.role==='Scope'?'':'warn'),kValue(r.op+' '+r.text)])))
}
function kRisks(rs){
 return rs.length?'<details class="krisk"><summary>'+rs.length+' 项需核对 · '+esc(rs[0])+'</summary>'+rs.map(x=>'<p>'+esc(x)+'</p>').join('')+'</details>':''
}
function kMembers(ids,spec=null){
 const params=Object.entries(spec||{})
 return grid(['来源 Campaign','字段',...params.map(([key,p])=>esc(p.name)),'审核','原始逻辑'],ids.map(id=>{
  const a=kmembers.get(id)
  return row([esc(a.campaign),B('k-candidate',esc(a.field),'link',id),...params.map(([key])=>esc(a.params[key]?.value)),kReview(a),B('k-code','查看 SAS','link',id)])
 }))
}
function kTemplate(g){
 const logic=g.logic
 const params=Object.entries(g.parameters)
 const label=t=>t.replace(/\$(\w+)/g,(v,k)=>'$'+(g.parameters[k]?.name||k))
 return '<p>'+pill(kl(logic.entity))+'　'+esc(logic.keys.join(' × '))+'　'+esc(g.campaigns.length)+' 个 Campaign · '+g.instances.length+' 个实例</p>'+
 '<div class="klogic"><small>标准化取值</small><div>'+kValue(label(logic.formula))+'</div>'+
 (logic.scope.length?'<small>属性范围</small>'+logic.scope.map(t=>'<div>'+kValue(label(t))+'</div>').join(''):'')+'</div>'+
 kRisks(g.risks)+'<h3>参数对比</h3>'+
 (params.length?grid(['参数','类型','用途','已观测值'],params.map(([key,p])=>row([kValue(p.name),esc(p.type+' '+p.unit),esc(kl(p.kind)),esc(p.values.join(' / '))]))):'<p class="muted">未发现可归纳的参数。</p>')+
 '<h3>独立的属性实例</h3>'+grid(['实例','取值','来源数'],g.instances.map(id=>{const i=K.instances.find(x=>x.id===id);return row([B('k-match',esc(id),'link',id),esc(kParams(i.values)),i.members.length])}))+
 '<h3>逐个 Campaign 核对参数和原始代码</h3><div class="kcompare">'+kMembers(g.members,g.parameters)+'</div>'+ 
 '<p class="muted">点击字段调整分组。相同结构只构成候选，仍需核对缺失值、连接基数和计算范围。</p>'
}
function kMatch(a){
 const r=a.review?.edit
 return '<div class="row">'+pill(kl(a.entity))+' '+kkeys(a)+'<span class="grow"></span>'+B('k-template','查看模板','',a.template)+'</div>'+
 '<div class="klogic"><small>'+esc(kParams(a.values))+'</small><div>'+kValue(a.formula)+'</div></div>'+
 (r?'<p>审核选择　'+esc(kl(r.action)+' '+r.code)+'</p>':'')+
 '<h3>已有属性候选</h3>'+(a.matches.length?grid(['属性目录','匹配依据','差异'],a.matches.map(m=>row([B('k-entry',esc(m.name),'link',m.code)+'<br>'+kValue(m.code),esc(m.reasons.join('，')),m.risks.length?'<span class="kwarn">'+esc(m.risks.join('，'))+'</span>':'待人工核实']))):'<p>没有找到目录候选。可从参考目录中手动选择或建议新建。</p>')+
 '<h3>Schema Matching 字段映射</h3>'+(a.mapping.length?grid(['源字段','目标字段','映射类型','裁决'],a.mapping.map(m=>row([kValue(m.source),kValue(m.target),esc(m.type),pill(m.decision||'未裁决',m.usable?'ok':'warn')]))):'<p class="muted">'+esc(a.sources.join('，')||'上游列待确认')+' · 尚无对应的字段映射</p>')+
 '<h3>来源</h3>'+kMembers(a.members)
}
function editK(a){
 const prev=a.review?.edit
 let body=''
 if(stage===6){
  body='<div class="kform"><label>业务名称<input id="kName" value="'+esc(a.name)+'"></label><label>分类<select id="kKind">'+ko(K.kinds,a.kind)+'</select></label>'+
  '<label>主体<select id="kEntity">'+ko(K.entities,a.entity)+'</select></label><label>粒度键（逗号分隔）<input id="kKeys" value="'+esc(a.keys.join(', '))+'"></label>'+
  '<label>模板分组标记<input id="kSplit" placeholder="留空按结构分组" value="'+esc(a.split)+'"></label><label>处理<select id="kKeep">'+option('yes',a.keep?'yes':'no','保留并进入模板归纳')+option('no',a.keep?'yes':'no','折叠并保留证据')+'</select></label></div>'+
  '<p class="muted">相同结构使用不同分组标记可以拆分模板。清空标记可重新归组。</p>'+
  grid(['条件','用途'],a.rules.map(r=>row([kValue(r.text),'<select class="kRole" aria-label="条件用途">'+ko(K.roles,r.role)+'</select>'])))
 }else if(stage===7){
  body='<label>模板名称 <input id="kName" value="'+esc(a.name)+'"></label>'+grid(['参数位置','名称','用途'],Object.entries(a.parameters).map(([key,p])=>row([esc(key),'<input class="kParam" aria-label="参数名称" value="'+esc(p.name)+'">','<select class="kType" aria-label="参数用途">'+ko(p.kind==='Runtime'||key.startsWith('AS_OF_DATE')?['Runtime','Attribute','Fixed']:['Attribute','Fixed'],p.kind)+'</select>'])))+
  '<p>修改实例参数后会重新计算实例，并重新匹配参考目录。</p>'
 }else{
  body='<div class="kform"><label>处理<select id="kDecision">'+ko(['defer','link','new','reject'],prev?.action||'defer')+'</select></label><label>目录属性<select id="kCode">'+option('','','请选择目录属性')+K.catalog.map(r=>option(r.attr_code,prev?.code,r.attr_code+' · '+r.name_cn+' · '+r.status)).join('')+'</select></label></div><p>记录关联或新建建议。不会改写外部属性目录。</p>'
 }
 const allowed=kmode==='published'&&(stage===6||a.ready)
 body+=kRisks(a.risks||[])+'<label class="knote">审核说明<textarea id="kNote" rows="2" maxlength="600" placeholder="填写依据、例外或未决问题"></textarea></label>'+
 '<p class="muted">'+(allowed?'确认将保留审核人、时间、分析依据与版本。':kmode==='draft'?'草稿只保存建议。正式确认请选择已发布基线。':'先在上一步确认此项涉及的所有上游候选。')+'</p>'
 modal(stages[stage-1]+' · '+a.name,body,'<input class="actor" aria-label="签名" placeholder="审核人姓名" value="'+esc(actor)+'">'+B('k-save','保存建议','', 'draft')+B('k-save','确认本项','main','confirm',!allowed),true)
}
async function saveK(confirm){
 const a=kactive
 let edit
 if(stage===6){
  edit={name:$('#kName').value,keys:$('#kKeys').value.toUpperCase().split(/[\s,，]+/).filter(Boolean),entity:$('#kEntity').value,kind:$('#kKind').value,split:$('#kSplit').value.trim(),keep:$('#kKeep').value==='yes',roles:Array.from(document.querySelectorAll('.kRole'),el=>el.value)}
 }else if(stage===7){
  let parameters={}
  Object.keys(a.parameters).forEach((key,i)=>{parameters[key]={name:document.querySelectorAll('.kParam')[i].value,kind:document.querySelectorAll('.kType')[i].value}})
  edit={name:$('#kName').value,parameters}
 }else edit={action:$('#kDecision').value,code:$('#kCode').value}
 await api('knowledge',{...requestK(),ticket:K.ticket,actor,stage:'M'+(stage-3),basis:a.basis,edit,confirm,note:$('#kNote').value,subject:kc})
 await reloadK(confirm?'已确认并记录版本':'已保存审核建议')
}
async function reloadK(message){
 dialog.close()
 project=await api('project')
 X.ticket=project.ticket
 K=null
 await knowledgeView()
 notify(message)
}
async function knowledgeAction(action,id){
 if(action==='k-refresh'){K=null;return knowledgeView()}
 if(!K)return notify('正在分析，请稍候')
 if(action.startsWith('k-deliver'))return deliveryAction(action,id)
 if(action==='k-pick'){kp[stage]=id;return paintK()}
 if(action==='k-about'){
  return modal('分析范围', '<p>'+(kmode==='draft'?'当前 Campaign 使用工作台的 DAG。其他 Campaign 使用已保存的执行草稿或推荐顺序。':'每个 Campaign 只取最新校验通过的已发布基线。')+' 结果均未运行 SAS。</p>'+
  grid(['Campaign','参考版本','保留项'],Object.entries(K.campaigns).map(([c,d])=>row([esc(c),esc(d.version),d.candidates.filter(a=>a.keep).length])))+
  Object.entries(K.excluded).map(([c,r])=>'<p>'+esc(c+' · '+r)+'</p>').join('')+'<p>建议按输入版本保存。重新选码或上游审核变化后，下游决定需重新核对。</p>')
 }
 if(action==='k-library'){
  return modal('参考目录与字段映射','<p>本机导入 UTF-8 CSV。导入会替换对应的参考快照，并重新计算匹配，不会修改原系统。</p>'+
   '<p>属性目录　'+K.catalog.length+' 项 · '+esc(K.snapshots.catalog)+'</p><p>字段映射　'+K.mappingCount+' 条 · '+esc(K.snapshots.mapping)+'</p>'+
   '<div class="row"><select aria-label="导入类型" id="kResource">'+option('catalog','','属性目录 attributes.csv')+option('mapping','','字段映射 mapping_reviewed.csv')+'</select><input id="kFile" aria-label="CSV 文件" type="file" accept=".csv"></div>'+
   '<p class="muted">目录必填 attr_code、name_cn、grain、status。字段映射使用 Schema Matching 6.12，只有 CONFIRMED 和 CHANGED 才参与推荐。</p>'+
   grid(['编码','名称','主体','状态'],K.catalog.slice(0,100).map(r=>row([esc(r.attr_code),esc(r.name_cn),esc(r.grain),esc(r.status)]))),
   reviewControls('k-import','确认替换所选快照'),true)
 }
 if(action==='k-import'){
  const f=$('#kFile').files[0]
  if(!f||f.size>3000000)throw Error('请选择 3 MB 以内的 CSV 文件')
  await api('reference',{ticket:K.ticket,actor,kind:$('#kResource').value,csv:new TextDecoder('utf-8',{fatal:true}).decode(await f.arrayBuffer())})
  return reloadK('参考快照已更新')
 }
 if(action==='k-export'){
  const a=document.createElement('a')
  a.download='CaK_M3-M5_'+kmode+'.json'
  a.href=URL.createObjectURL(new Blob([JSON.stringify(K,null,2)],{type:'application/json'}))
  a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1500);return
 }
 if(action==='k-entry'){
  const r=K.catalog.find(x=>x.attr_code===id)
  return modal(r.name_cn,grid(['目录字段','内容'],Object.entries(r).map(([k,v])=>row([esc(k),esc(v)]))))
 }
 if(action==='k-edit')return editK(kactive)
 if(action==='k-save')return saveK(id==='confirm')
 if(action==='k-template'||action==='k-match'||action==='k-candidate'){
  const n=action==='k-candidate'?6:action==='k-template'?7:8
  if(n===6)kc=kmembers.get(id).campaign
  kp[n]=id;return show(n)
 }
 const a=kmembers.get(id),d=K.campaigns[a.campaign]
 if(action==='k-graph'){
  let report,steps,dag
  if(kmode==='published'){
   const data=await api('baseline',{campaign:kc,version:d.version})
   ;({report,steps,dag}=data)
  }else{
   const data=kc===C?X:await api('inspect',{campaign:kc})
   report=data.report;steps=data.result.steps;dag=data.result
  }
  const index=report.attributes.findIndex(x=>x.version===a.version&&x.field===a.field)
  if(index<0)return knowledgeAction('k-code',id)
  modal('字段 DAG · '+a.name,'<div id="kg"></div>','',true)
  drawFieldGraph($('#kg'),report,steps,index,null,false,dag);return
 }
 if(action==='k-code'){
  const ids=[...new Set([...a.steps].reverse().concat(a.rules.map(r=>r.step)))]
  return modal(a.campaign+' · '+a.field,ids.map(i=>{
   const s=d.steps[i]
   return '<h3>'+esc(i+'　'+s.path+' · L'+s.line)+'</h3><pre>'+esc(s.original)+'</pre>'+(s.resolved!==s.original?'<details><summary>显示本次分析值</summary><pre>'+esc(s.resolved)+'</pre></details>':'')
  }).join(''),'',true)
 }
}

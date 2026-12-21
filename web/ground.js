'use strict';
// Benchmark prototype. This module never writes to CaK's review or publication APIs.
const CaKGround = (() => {
 const h=x=>String(x??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;').replaceAll("'",'&#39;')
 const leaf=s=>s.split('/').pop()
 const key=a=>a.version+'.'+a.field
 const mid=a=>a.step+'|'+key(a)
 const rid=(s,j)=>s.id+'#'+j
 
 const btn=(a,t,k='',cl='',disabled=false)=>'<button type="button" data-do="'+a+'" data-key="'+h(k)+'" class="'+cl+'" '+(disabled?'disabled':'')+'>'+t+'</button>'
 const opt=(v,name,current)=>'<option value="'+h(v)+'" '+(current===v?'selected':'')+'>'+h(name)+'</option>'
 const status=(yes,unknown)=>unknown?'待查':yes?'已核对':'待审'
 const dot=(yes,unknown)=>'<i aria-hidden="true" class="gdot '+(unknown?'gu':yes?'gy':'')+'">'+(unknown?'?':yes?'✓':'')+'</i>'
 const roleLabel=c=>c.kind==='WHERE'?'客群筛选':role(c)
 const roles=['属性范围','分组键','客群筛选','关联条件','执行逻辑','其他','待查']
 const role=c=>({'HAVING':'客群筛选','ON':'关联条件','GROUP BY':'分组键','IF':'执行逻辑'})[c.kind]||'属性范围'
 const lineFor=(s,a)=>{
  if(!a)return s.line
  const lines=s.original.toUpperCase().split('\n'),q=a.field.toUpperCase()
  let j=lines.findIndex(l=>l.includes(' AS '+q+',')||l.trim().endsWith(' AS '+q))
  if(j<0)j=lines.findIndex(l=>l.includes(a.expression.toUpperCase())&&!l.trim().startsWith('IF '))
  if(j<0)j=lines.findIndex(l=>l.includes('.*')||l.trim().startsWith('SET '))
  return s.line+Math.max(j,0)
 }
 function model(data){
  const steps=data.steps,attrs=data.attrs
  const byStep=new Map(steps.map(s=>[s.id,s])),byId=new Map(attrs.map(a=>[mid(a),a]))
  const rows=new Map(steps.map(s=>[s.id,[]]))
  const columns=new Map()
  for(const a of attrs){
   rows.get(a.step)?.push(a)
   columns.set(key(a),a)
   for(const d of a.depends)if(d.version&&!columns.has(key(d)))columns.set(key(d),d)
  }
  const targets=attrs.filter(a=>/^WRK\.(BASE|CLEAN|TARGET)$/.test(a.table))
  const initial=targets.find(a=>a.table==='WRK.CLEAN'&&a.field==='METRIC_WAN')||targets[0]||attrs[0]
  const stepOf=a=>byStep.get(a.step)
  const mapping=(a,d)=>d.edits[mid(a)]||a
  const rules=s=>s.conditions||[]
  const blank=()=>({checks:{},edits:{},rules:{},sources:{},full:{},log:[]})
  function path(target,d){
   const seen=new Set(),nodes=[],leaves=new Set(),missing=new Set()
   function visit(a){
    if(seen.has(mid(a)))return
    seen.add(mid(a))
    const val=mapping(a,d)
    for(const dep of val.depends){
     const prior=byId.get(mid(dep))
     if(prior)visit(prior)
     else if(dep.version&&!dep.step&&!dep.table?.startsWith('WORK.'))leaves.add(key(dep))
     else missing.add((dep.table||'?')+'.'+dep.field)
    }
    if(!val.depends.length&&/count\s*\(\s*\*|\[\s*\*\s*\]/i.test(val.expression))missing.add('行数或数组来源')
    nodes.push(a)
   }
   visit(target)
   const checked=nodes.filter(a=>d.checks[mid(a)]==='ok').length
   const ruleIds=[...new Set(nodes.flatMap(a=>rules(stepOf(a)).map((_,j)=>rid(stepOf(a),j))))]
   const nr=ruleIds.filter(id=>d.rules[id]?.ok).length
   const l1=d.sources[mid(target)]?.status==='ok'
   const l2=nodes.length===checked&&nr===ruleIds.length&&!missing.size
   const reviewed=d.sources[mid(target)]?.values||[]
   const mismatch=l1&&(reviewed.length!==leaves.size||reviewed.some(v=>!leaves.has(v)))
   return {nodes,leaves:[...leaves],missing:[...missing],checked,ruleIds,nr,l1,l2,mismatch,full:l1&&l2&&!mismatch&&!!d.full[mid(target)]}
  }
  function change(d,op){
   const next=structuredClone(d)
   const touched=new Set()
   if(op.type==='source'){
    next.sources[op.id]={status:op.status,values:op.values,note:op.note||''}
    delete next.full[op.id]
   }
   if(op.type==='full')next.full[op.id]=op.value
   if(op.type==='map'){
    for(const id of op.ids){next.checks[id]=op.status;touched.add(id)}
    if(op.edit)next.edits[op.ids[0]]=op.edit
   }
   if(op.type==='rules'){
    for(const [id,value] of Object.entries(op.items)){next.rules[id]=value;touched.add(id)}
   }
   for(const id of new Set([...Object.keys(d.full),...Object.keys(d.sources)])){
    const a=byId.get(id);if(!a)continue
    const before=path(a,d)
    if(before.nodes.some(v=>touched.has(mid(v)))||before.ruleIds.some(k=>touched.has(k))){
     delete next.full[id]
     if(op.edit)delete next.sources[id]
    }
   }
   return next
  }
  return {steps,attrs,byId,byStep,rows,columns,stepOf,targets,initial,mapping,rules,blank,path,change}
 }
 const tour=[
  ['从目标字段反查','从 WRK.CLEAN.METRIC_WAN 反查本金。紫色是取值路径，琥珀色分支是影响记录或执行的条件。','核对来源'],
  ['L1 · 来源已核对','本例将 ODS.TERM_CONTRACT.PRINCIPAL 记为取值来源。日期、币种和分组键留在条件分支中。','定位 S19 代码'],
  ['切换到 Code View','02_Measure.sas 第 6、7 行分别汇总本金和去重计数。演示已勾选 METRIC 与 ACCOUNTS 两条映射。','演示批量核对'],
  ['一次核对两条映射','METRIC 与 ACCOUNTS 的映射已在演示副本中核对。分组、范围及 5 万元门槛仍需单独核实。','核对 S19 条件'],
  ['同一步骤的条件可以共享','WHERE 限定合同范围，GROUP BY 确定客户粒度，HAVING 的 5 万元门槛归为客群筛选。','返回 Field View'],
  ['返回后保留审核进度','S19 的取值和三个条件已同步。S31 第 35 行将金额除以 10,000，%eligible 还会再次筛选客群。','核对万元换算'],
  ['两种视图共用同一份记录','METRIC_WAN 已核对 2 / 5 个取值步骤。S30、S32、S35 和剩余条件仍待审核，不能据此确认完整血缘。','进入我的草稿']
 ]
 function demo(m,index){
  let draft=m.blank()
  const target=m.initial,p=m.path(target,draft)
  const s=m.byStep.get('S19'),items=m.rows.get('S19')||[]
  const ids=items.filter(a=>['METRIC','ACCOUNTS'].includes(a.field)).map(mid)
  const apply=op=>{draft=m.change(draft,op)}
  if(index>=1)apply({type:'source',id:mid(target),status:'ok',values:p.leaves})
  if(index>=3)apply({type:'map',ids,status:'ok'})
  if(index>=4)apply({type:'rules',items:Object.fromEntries(m.rules(s).map((c,j)=>[rid(s,j),{role:role(c),ok:true}]))})
  if(index>=6)apply({type:'map',ids:[mid(p.nodes.find(a=>a.step==='S31'))],status:'ok'})
  return {draft,ids,view:index>=2&&index<5?'code':'field',step:index>=5?'S31':'S19'}
 }
 function start(root,data,opts={}){
  const m=model(data),projectKey=document.documentElement.dataset.cak
  const storageKey='CaK.GT.proto.3.'+(projectKey?projectKey+'.':'')+data.campaign+'.'+data.preview
  if(!m.initial){root.textContent='没有可供审核的字段。';return}
  let local={draft:m.blank(),user:'',target:mid(m.initial),focus:'',view:'field',step:'S19',time:''},error=''
  try{const raw=localStorage.getItem(storageKey)??(!projectKey&&localStorage.getItem('CoK.GT.proto.3.'+data.campaign+'.'+data.preview));if(raw)local=JSON.parse(raw)}catch{error='浏览器未允许本地保存，请导出草稿'}
  let draft,target,focus,view,step,guide=-1,checked=new Set(),resolved=false,search='',table='',notice='',undo=[],expanded=new Set(),panel='',fullCode=false
  const canDemo=m.initial.field==='METRIC_WAN'&&['S19','S31','S35'].every(s=>m.path(m.initial,m.blank()).nodes.some(a=>a.step===s))&&m.rows.get('S19').some(a=>a.field==='ACCOUNTS')
  const sel=s=>root.querySelector(s)
  const currentPath=()=>m.path(target,draft)
  const curMap=a=>m.mapping(a,draft)
  const yes=a=>draft.checks[mid(a)]==='ok'
  const unknown=a=>draft.checks[mid(a)]==='unknown'
  const rt=(s,j)=>draft.rules[rid(s,j)]||{role:s.id==='S19'?role(s.conditions[j]):roleLabel(s.conditions[j]),ok:false}
  const save=(changed=false)=>{
   if(guide>=0)return
   Object.assign(local,{draft,target:mid(target),focus:focus?mid(focus):'',step:step.id,view})
   if(changed)local.time=new Date().toLocaleTimeString('zh-CN',{hour12:false})
   try{localStorage.setItem(storageKey,JSON.stringify(local));error=''}catch{error='本地保存失败，请导出草稿'}
  }
  function load(){
   guide=-1;draft=local.draft
   target=m.byId.get(local.target)||m.initial
   focus=m.byId.get(local.focus)||currentPath().nodes[0]
   view=local.view
   step=view==='code'?m.byStep.get(local.step)||m.stepOf(focus):m.stepOf(focus)
   if(view==='code'&&focus.step!==step.id)focus=m.rows.get(step.id)[0]
   table=target.version;expanded=new Set([step.node]);checked.clear();panel='';search='';notice=''
   render()
  }
  function guideTo(n){
   if(n<0||n>=tour.length)return load()
   guide=n
   const scene=demo(m,n)
   draft=scene.draft;target=m.initial;table=target.version;view=scene.view;step=m.byStep.get(scene.step)
   focus=currentPath().nodes.find(a=>a.step===step.id)
   checked=new Set(n===2?scene.ids:[]);expanded=new Set([step.node]);search='';notice='';panel=n===4?'rules':''
   resolved=n===4||n===5
   render()
  }
  function commit(op,title){
   if(guide>=0)return
   undo.push(draft);if(undo.length>40)undo.shift()
   draft=m.change(draft,op)
   draft.log.push({time:new Date().toISOString(),reviewer:local.user||'本机草稿',view,target:mid(target),step:step.id,title,op})
   notice=title;save(true)
  }
  function move(a,nextView='field'){
   view=nextView;focus=a;step=m.stepOf(a);expanded.add(step.node)
   checked.clear();search='';panel='';fullCode=false
  }
  function pick(a){
   target=a;table=a.version
   const list=currentPath().nodes
   move(list.find(v=>!yes(v))||a)
  }
  const progress=a=>{
   const p=m.path(a,draft)
   return p.full?'完成':p.checked+'/'+p.nodes.length
  }
  function fieldNav(){
   const versions=[...new Set(m.targets.map(a=>a.version))]
   if(!versions.includes(table))versions.push(table)
   let fields=m.attrs.filter(a=>a.version===table)
   fields.sort((a,b)=>Number(b.field==='METRIC_WAN')-Number(a.field==='METRIC_WAN')||Number(b.field==='ACCOUNTS')-Number(a.field==='ACCOUNTS'))
   return '<div class="gt-navhead"><b>目标字段</b><small>'+fields.length+' 列</small></div><select id="gtTable" aria-label="目标表版本">'+versions.map(v=>opt(v,v,table)).join('')+'</select><input id="gtFind" type="search" placeholder="搜索字段" aria-label="搜索字段" value="'+h(search)+'"><div class="gt-list">'+fields.map(a=>{
    const p=m.path(a,draft),mark=p.full?'✓':p.checked||p.l1?'◐':'○'
    return btn('target','<span class="gt-flag">'+mark+'</span><b>'+h(a.field)+'</b><small>'+progress(a)+'</small>',mid(a),'gt-target '+(mid(a)===mid(target)?'selected':''))
   }).join('')+'<p id="gtEmpty" hidden>未找到匹配字段</p></div><div class="gt-foot">右侧数字为已核对的取值步骤数</div>'
  }
  function fileNav(){
   return '<div class="gt-navhead"><b>执行顺序</b><small>'+data.nodes.length+' 个脚本</small></div><div class="gt-list">'+data.nodes.map(n=>{
    const ss=m.steps.filter(s=>s.node===n.id),open=expanded.has(n.id)
    return btn('file','<span>'+(open?'⌄':'›')+'</span><b>'+h(leaf(n.path))+'</b>',n.id,'gt-file '+(n.id===step.node?'active':''))
     +(open?ss.map(s=>{
      const rs=m.rows.get(s.id)
      return btn('step','<b>'+s.id+'</b><span>'+h(s.writes[0]?.table||s.original.split(/\s+/).slice(0,2).join(' '))+'</span><small>'+(rs.length?rs.filter(yes).length+'/'+rs.length:'—')+'</small>',s.id,'gt-step '+(step===s?'selected':''))
     }).join(''):'')
   }).join('')+'</div><div class="gt-foot">包含展开的公共宏与 Include</div>'
  }
  function graph(p){
   const nodes=[],arcs=[],positions=new Map(),branches=[]
   const add=(id,text,sub,a=null,dep=0)=>{
    if(positions.has(id))return
    const node={id,text,sub,a,dep}
    nodes.push(node);positions.set(id,node)
   }
   for(const a of p.nodes){
    const val=curMap(a)
    let rank=0
    for(const d of val.depends){
     if(!positions.has(mid(d)))add(mid(d),d.field,d.version||d.table||'未解析')
     arcs.push([mid(d),mid(a)])
     rank=Math.max(rank,positions.get(mid(d)).dep+1)
    }
    add(mid(a),a.field,a.version,a,rank)
   }
   const layers=[]
   for(const n of nodes)(layers[n.dep]??=[]).push(n)
   const width=Math.max(1,...layers.map(l=>l.length))*505
   const height=layers.length*75+4
   const rulesFor=s=>m.rules(s).map((c,j)=>rt(s,j))
   for(const level of layers)level.forEach((n,i)=>{
    n.x=(width-level.length*505)/2+i*505+13
    n.y=n.dep*75+6
   })
   const arrows=arcs.map(([from,to])=>{
    const a=positions.get(from),b=positions.get(to)
    const x=a.x+122,y=a.y+56,z=b.x+122
    return '<path d="M'+x+' '+y+' V'+(y+8)+' H'+z+' V'+(b.y-3)+'" marker-end="url(#gArrow)"/>'
   })
   let html=''
   for(const n of nodes){
    const a=n.a,s=a&&m.stepOf(a),chosen=a&&focus===a,x=n.x,y=n.y
    const tag=a?s.id:'源'
    const isTarget=a===target
    html+='<div class="gt-nodebox" style="left:'+x+'px;top:'+y+'px">'+btn(a?'node':'source',
     '<span class="gt-tag">'+tag+'</span><span class="gt-node-title"><b>'+h(n.text)+'</b><small>'+h(n.sub)+'</small></span>'+dot(a?yes(a):p.l1,a?unknown(a):p.mismatch||p.missing.length>0),a?mid(a):'',
     'gt-node '+(chosen?'chosen ':'')+(isTarget?'end ':'')+((a?yes(a):p.l1)?'pass ':''))+'</div>'
    const ruleList=s?rulesFor(s):[]
    if(!a){
     html+='<div class="gt-branch source" style="left:'+(x+275)+'px;top:'+(y+6)+'px">取值来源 · L1<br><b>'+h(p.mismatch?'来源有差异，点击核对':p.l1?'已核对来源':'点击源节点核对')+'</b></div>'
     continue
    }
    const name=curMap(a).expression
    const op=s.id==='S35'?'公共宏 %suppress':s.id==='S32'&&a.field==='METRIC_WAN'?'透传 · 仅修改 PRIORITY':name.toUpperCase()===a.field?'直接透传':name
    const labels=[...new Set(ruleList.map(r=>r.role))].join(' · ')
    if(ruleList.length){
     branches.push('<path stroke="#c38a39" marker-end="url(#gSide)" d="M'+(x+274)+' '+(y+27)+' h-26"/>')
    }
    html+='<div class="gt-branchbox" style="left:'+(x+274)+'px;top:'+y+'px">'+btn(ruleList.length?'rule-node':'node','<b>'+h(op)+'</b><small>'+h(labels||'查看字段映射')+(ruleList.length?'　'+ruleList.filter(r=>r.ok).length+'/'+ruleList.length:'')+'</small>',mid(a),'gt-branch '+(ruleList.length?'rule':'')+(ruleList.length&&ruleList.every(r=>r.ok)?' done':''))+'</div>'
   }
   const marker=(id,col)=>'<marker id="'+id+'" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="5" markerHeight="5" orient="auto"><path d="M0 0L10 5L0 10Z" fill="'+col+'"/></marker>'
   return '<div class="gt-graph" role="region" aria-label="字段取值与规则分支"><div class="gt-surface" style="width:'+width+'px;height:'+height+'px"><svg width="'+width+'" height="'+height+'" aria-hidden="true"><defs>'+marker('gArrow','#7267c8')+marker('gSide','#c38a39')+'</defs><g fill="none" stroke="#7267c8" stroke-width="1.8">'+arrows.join('')+branches.join('')+'</g></svg>'+html+'</div></div>'
  }
  function evidence(){
   const a=focus&&focus.step===step.id?focus:null,ln=lineFor(step,a)
   const file=leaf(step.path),s=resolved?step.resolved:step.original
   const hit=panel==='rules'?m.rules(step).map(c=>c.kind.toUpperCase()):[]
   const lines=s.trimEnd().split('\n').map((v,j)=>{
    const mark=hit.length?hit.some(k=>v.trim().toUpperCase().startsWith(k+' ')):step.line+j===ln
    const code=h(v).replace(/\b(select|from|where|as|case|when|then|else|end|join|inner|left|on|and|or|not|in|between|by|order|group|having|calculated|create|table|data|set|run|if|distinct|sum|count|min|max|mean)\b/gi,'<b>$1</b>')
    return '<div class="gt-line '+(mark?'hot':'')+'"><span>'+(resolved?'·':step.line+j)+'</span><code>'+code+'</code></div>'
   }).join('')
   return '<div class="gt-code '+(fullCode?'expanded':'')+'"><div class="gt-codehead"><strong>'+step.id+'　'+h(file)+'</strong><small>'+(resolved?'解析值':'L'+ln)+'</small><i></i>'+btn('resolve',resolved?'看原始 SAS':'看解析值')+btn('expand',fullCode?'收起':'展开')+'</div><div class="gt-lines" tabindex="0">'+lines+'</div></div>'
  }
  function codeTable(){
   const rows=m.rows.get(step.id),count=rows.filter(yes).length
   return '<div class="gt-mapbar"><b>字段映射</b><small>'+count+' / '+rows.length+' 已核对</small><i></i>'+btn('batch','核对所选 ('+checked.size+')','','gt-primary',!checked.size||guide>=0)+'</div><div class="gt-maplist"><table><thead><tr><th><input type="checkbox" aria-label="全选本步映射" id="gtAll" '+(checked.size&&checked.size===rows.length?'checked':'')+' '+(guide>=0?'disabled':'')+'></th><th>输出字段</th><th>取值来源</th><th>表达式</th><th>状态</th></tr></thead><tbody>'+rows.map(a=>{
    const id=mid(a),val=curMap(a)
    return '<tr class="'+(a===focus?'gt-here':'')+'"><td><input type="checkbox" aria-label="选择 '+h(a.field)+'" data-row="'+h(id)+'" '+(checked.has(id)?'checked':'')+' '+(guide>=0?'disabled':'')+'></td><td>'+btn('row',h(a.field),id,'gt-text')+'</td><td>'+h(val.depends.map(v=>v.field).join(', ')||'—')+'</td><td><code>'+h(val.expression)+'</code></td><td>'+dot(yes(a),unknown(a))+' '+status(yes(a),unknown(a))+'</td></tr>'
   }).join('')+'</tbody></table>'+(!rows.length?'<p>当前步骤无已解析输出字段。可查看原始 SAS。</p>':'')+'</div>'
  }
  function inlineRule(){
   const rr=m.rules(step)
   return '<div class="gt-heading"><b>条件与分组</b><small>本步骤共享</small></div>'+rr.map((c,j)=>{
    const r=rt(step,j)
    return '<div class="gt-ruleitem"><label>'+dot(r.ok,r.role==='待查')+' <b>'+h(c.kind)+'</b><select data-role="'+j+'" aria-label="'+h(c.kind)+' 归属" '+(guide>=0?'disabled':'')+'>'+roles.map(v=>opt(v,v,r.role)).join('')+'</select></label><code>'+h(c.expression)+'</code></div>'
   }).join('')+(rr.length?btn('rules-ok','核对本步条件 ('+rr.length+')','','gt-primary gt-wide',guide>=0):'<p>当前步骤没有提取到独立条件。</p>')+'<p class="gt-help">确认结果供本步骤各字段引用。条件归类与取值映射分别记录。</p>'
  }
  function sourcePanel(p){
   const a=draft.sources[mid(target)]
   return '<div class="gt-heading"><b>L1 · 取值来源</b>'+dot(p.l1,a?.status==='unknown')+'</div><p>追溯到原始输入列，每行填写一个字段。</p><textarea aria-label="原始取值来源" id="gtValues" rows="4" '+(guide>=0?'readonly':'')+'>'+h((a?.values||p.leaves).join('\n'))+'</textarea>'+
   (p.mismatch?'<p class="gt-warning">标注来源与图中取值路径不一致。请编辑上游依赖后重新核对。</p>':'')+(p.missing.length?'<p class="gt-warning">有未解析依赖，需核实 '+h(p.missing.join('、'))+'</p>':'')+
   '<p class="gt-help">此处仅标注最终来源。修改直接依赖请在对应步骤编辑映射。</p><label class="gt-check"><input id="gtComplete" type="checkbox" '+(guide>=0?'disabled':'')+'>我已检查是否遗漏其他取值来源</label>'+
   btn('source-ok','核对来源','','gt-primary gt-wide',guide>=0)+btn('source-unknown','暂时无法确定','','gt-wide',guide>=0)
  }
  function details(p){
   if(!focus)return '<div class="gt-inside"><b>'+step.id+' · 查看代码</b><p>此步骤没有输出字段映射。请选择其他执行步骤。</p></div>'
   const a=focus,id=mid(a),val=curMap(a)
   const related=m.targets.filter(t=>m.path(t,draft).nodes.includes(a))
   const isPath=p.nodes.includes(a),allRules=m.rules(step),rn=allRules.filter((c,j)=>rt(step,j).ok).length
   let body=''
   if(panel==='source')body=sourcePanel(p)
   else if(panel==='rules')body=inlineRule()
   else if(panel==='edit'){
    const choices=[...m.columns.entries()].filter(([k,d])=>d.version&&(!d.step||Number(d.step.slice(1))<Number(a.step.slice(1)))).sort(([a],[b])=>a.localeCompare(b))
    body='<div class="gt-heading"><b>编辑此步取值</b></div><p>直接依赖 · 每行一个带版本的字段</p><textarea rows="3" id="gtDeps" aria-label="直接依赖">'+h(val.depends.map(key).join('\n'))+'</textarea><select id="gtAdd" aria-label="添加来源"><option value="">＋ 添加上游字段</option>'+choices.map(([k])=>opt(k,k,'')).join('')+'</select><p>表达式</p><textarea rows="3" id="gtExpr" aria-label="表达式">'+h(val.expression)+'</textarea><p class="gt-help">保存后重新计算受影响的路径，相关来源和完整性将待复核。</p>'+btn('apply','保存修订并待复核','','gt-primary gt-wide')+btn('mapping','取消','','gt-wide')
   }else if(panel==='full'){
    body='<div class="gt-heading"><b>L3 · 完整性复核</b></div>'+p.nodes.map(v=>btn('node',dot(yes(v),unknown(v))+' '+h(v.step+'　'+v.field),mid(v),'gt-fullrow')).join('')+
     '<p>条件与分组　'+p.nr+' / '+p.ruleIds.length+'</p>'+(p.mismatch?'<p class="gt-warning">标注来源与图中路径不一致，需先修订。</p>':'')+'<p class="gt-help">需先核对 L1、所有取值映射和沿途条件。仍须对照 SAS 检查遗漏。</p><label class="gt-check"><input type="checkbox" id="gtFull" '+(!p.l1||!p.l2||p.mismatch||guide>=0?'disabled':'')+'>我已检查遗漏步骤、来源和条件</label>'+btn('full-ok',p.full?'撤销完整标记':'标记路径完整','','gt-primary gt-wide',guide>=0||!p.l1||!p.l2||p.mismatch)
   }else{
    const desc=step.id==='S19'?'按 CUST_ID 分组。HAVING 的门槛在本金汇总后筛选客户。':step.id==='S31'&&a.field==='METRIC_WAN'?'万元换算只改变数值单位。%eligible 另行限定客群。':step.id==='S32'&&a.field==='METRIC_WAN'?'此步改写 PRIORITY，METRIC_WAN 从上一版原值传入。':step.id==='S35'?'05_Hygiene.sas 调用公共宏 %suppress，按客户键排除名单。':'请核对输入、表达式及表版本。'
    body='<div class="gt-heading"><b>'+step.id+' · '+h(a.field)+'</b>'+dot(yes(a),unknown(a))+'</div><small>'+h(a.version)+'</small><label class="gt-label">直接来源</label><code class="gt-value">'+h(val.depends.map(key).join(' + ')||'未识别直接列')+'</code><label class="gt-label">计算表达式'+(draft.edits[id]?' · 已修订':'')+'</label><code class="gt-exp">'+h(val.expression)+'</code>'+
    '<p class="gt-help">'+desc+'</p>'+btn('switch',view==='field'?'在 Code View 定位 '+step.id:'查看此字段的上游图','','gt-wide gt-secondary')+
    btn('map-ok',yes(a)?'撤销本条核对':'核对此条映射','','gt-primary gt-wide',guide>=0)+
    '<div class="gt-row">'+btn('edit','编辑依赖','','gt-text',guide>=0)+btn('unknown','标记待查','','gt-text',guide>=0)+'</div>'+
    (allRules.length?btn('rules','条件与分组　'+rn+'/'+allRules.length+'　›','','gt-wide'):'')+
    '<div class="gt-impacts"><b>关联目标</b>'+related.slice(0,8).map(t=>btn('target',h(t.version+'.'+t.field),mid(t),'gt-impact',guide>=0)).join('')+(!related.length?'<small>无已识别下游目标</small>':'')+'</div>'
   }
   return '<div class="gt-sidehead">'+btn('mapping','映射','','tab '+(!panel||panel==='edit'?'on':''))+btn('rules','条件 '+rn+'/'+allRules.length,'','tab '+(panel==='rules'?'on':''))+btn('source','来源','','tab '+(panel==='source'?'on':''))+btn('full','完整性','','tab '+(panel==='full'?'on':''))+'</div><div class="gt-inside">'+(view==='code'&&!isPath&&['source','full'].includes(panel)?'<p class="gt-warning">当前核对目标为 '+h(key(target))+'</p>':'')+body+'</div>'
  }
  function render(){
   const p=currentPath(),demoMode=guide>=0,t=tour[guide],isField=view==='field'
   const oldList=sel('.gt-list')?.scrollTop||0
   const left=isField?fieldNav():fileNav()
   const rc=step?.chain?.length?'　宏展开':''
   root.innerHTML='<div class="gt"><div class="gt-top"><strong>CaK</strong><span>Benchmark Center</span><small>／</small><b>'+h(data.campaign)+'</b><i></i><small class="gt-id">分析草稿 '+h(data.preview.slice(0,8))+'</small>'+ (opts.back?btn('exit','返回 CaK'):'')+
    (canDemo?btn('demo',demoMode?'退出演示':'联动演示','','gt-secondary'):'')+btn('export','导出草稿','','',demoMode)+'</div>'+
    '<div class="gt-title"><h1>字段血缘审核</h1><span>Ground Truth</span><i></i><div class="gt-toggle">'+btn('field','Field View','','tab '+(isField?'on':''))+btn('code','Code View','','tab '+(!isField?'on':''))+'</div></div>'+
    (demoMode?'<div class="gt-tour"><b>'+String(guide+1).padStart(2,'0')+' / 07</b><div><strong>'+t[0]+'</strong><span>'+t[1]+'</span></div>'+btn('prev','上一步','','',!guide)+btn('next',t[2]+' →','','gt-primary')+'</div>':'')+
    '<div class="gt-layout '+(panel?'has-panel ':'')+(isField?'is-field':'is-code')+'"><aside class="gt-nav">'+left+'</aside><section class="gt-work"><div class="gt-center">'+
    '<div class="gt-crumb"><div class="gt-name"><strong>'+h(target.table+'.'+target.field)+'</strong><small>　'+h(target.version.split('@').at(-1))+' 版</small></div><i></i>'+
    btn('source','L1 来源 '+(p.mismatch?'有差异':p.l1?'✓':'○'),'',p.l1&&!p.mismatch?'gt-passed':'')+btn('full','L2 映射 '+p.checked+'/'+p.nodes.length+' · 条件 '+p.nr+'/'+p.ruleIds.length,'',p.l2?'gt-passed':'')+btn('full','L3 完整 '+(p.full?'✓':'○'),'',p.full?'gt-passed':'')+'</div>'+
    (isField?graph(p)+evidence():'<div class="gt-script"><b>'+h(leaf(data.nodes[step.node].path))+rc+'</b><i></i>'+btn('return','返回 '+h(target.field),'','gt-text')+'</div>'+evidence()+codeTable())+
    '</div><aside class="gt-detail">'+details(p)+'</aside></section></div>'+
    '<div class="gt-bottom">'+(demoMode?'<b>演示副本 · 不保存</b>':'<input id="gtUser" aria-label="草稿记录人" placeholder="记录人（可选）" maxlength="60" value="'+h(local.user)+'"><small>'+h(error||(local.time?'已存本机 '+local.time:'仅保存在本浏览器'))+'</small>')+
    '<i></i><div class="gt-notice" role="status">'+h(notice||'辅助审核 · 未写入正式基线')+'</div>'+
    (demoMode?'':btn('history','记录 '+draft.log.length)+btn('undo','撤销','','',!undo.length)+btn('reset','重置'))+'</div><dialog id="gtHistory"></dialog></div>'
   const list=sel('.gt-list')
   if(list){
    list.scrollTop=oldList
    const on=list.querySelector('.selected')
    if(on&&(!isField||!search)&&(on.offsetTop<list.scrollTop||on.offsetTop+on.offsetHeight>list.scrollTop+list.clientHeight))list.scrollTop=Math.max(0,on.offsetTop-72)
   }
   const lines=sel('.gt-lines'),hot=sel('.gt-line.hot')
   if(hot&&lines)lines.scrollTop=hot.offsetTop<80?0:Math.max(0,hot.offsetTop-44)
   const graphEl=sel('.gt-graph'),chosen=sel('.gt-node.chosen')?.parentElement
   if(graphEl&&chosen){graphEl.scrollTop=Math.max(0,chosen.offsetTop-112);graphEl.scrollLeft=Math.max(0,chosen.offsetLeft-20)}
   if(!isField){
    const wrap=sel('.gt-maplist'),row=sel('tr.gt-here')
    if(row&&wrap)wrap.scrollTop=Math.max(0,row.offsetTop-60)
   }
   filter()
  }
  function filter(){
   const els=[...root.querySelectorAll('.gt-target')]
   for(const el of els)el.hidden=!el.textContent.toLowerCase().includes(search.toLowerCase())
   if(sel('#gtEmpty'))sel('#gtEmpty').hidden=els.some(b=>!b.hidden)
  }
  const message=t=>{notice=t;sel('.gt-notice').textContent=t}
  const lines=v=>[...new Set(v.split('\n').map(s=>s.trim().toUpperCase()).filter(Boolean))]
  function act(type,k){
   if(type==='exit')return opts.back?.()
   if(type==='demo')return guide>=0?load():guideTo(0)
   if(type==='next')return guideTo(guide+1)
   if(type==='prev')return guideTo(guide-1)
   if(guide>=0&&!['resolve','expand','source','mapping','rules','full','row','step','file','field','code','switch','return','node','rule-node','target'].includes(type))return message('演示仅预览，退出后可在个人草稿操作。')
   notice=''
   if(type==='target')pick(m.byId.get(k))
   if(type==='node'||type==='rule-node'){move(m.byId.get(k));if(type==='rule-node')panel='rules'}
   if(type==='field'||type==='return'){
    const nodes=currentPath().nodes
    move(nodes.includes(focus)?focus:(nodes.find(a=>a.step===step.id)||target))
   }
   if(type==='code')move(focus||target,'code')
   if(type==='switch'){
    if(view==='field')move(focus,'code')
    else {target=focus;table=target.version;move(focus)}
   }
   if(type==='file'){const n=Number(k);if(expanded.has(n))expanded.delete(n);else expanded.add(n)}
   if(type==='step'){
    step=m.byStep.get(k);focus=currentPath().nodes.find(a=>a.step===k)||m.rows.get(k)[0];checked.clear();panel='';fullCode=false
   }
   if(type==='row'){focus=m.byId.get(k);panel=''}
   if(type==='resolve')resolved=!resolved
   if(type==='expand')fullCode=!fullCode
   if(['rules','source','edit','full','mapping'].includes(type))panel=type==='mapping'?'':type
   if(type==='source-ok'||type==='source-unknown'){
    const values=lines(sel('#gtValues').value),ok=type==='source-ok'
    if(ok&&(!values.length||!sel('#gtComplete').checked))return message('请填写来源并检查遗漏后勾选确认。')
    commit({type:'source',id:mid(target),values,status:ok?'ok':'unknown'},ok?'已核对 L1 取值来源':'来源已标记待查')
    panel=''
   }
   if(type==='batch'){
    const ids=m.rows.get(step.id).map(mid).filter(id=>checked.has(id))
    if(!ids.length)return
    commit({type:'map',ids,status:'ok'},step.id+' 已批量核对 '+ids.length+' 条映射')
    checked.clear()
   }
   if(type==='map-ok'||type==='unknown'){
    const state=type==='unknown'?'unknown':yes(focus)?'pending':'ok'
    commit({type:'map',ids:[mid(focus)],status:state},step.id+' · '+focus.field+' '+status(state==='ok',state==='unknown'))
   }
   if(type==='apply'){
    const inputs=lines(sel('#gtDeps').value),expression=sel('#gtExpr').value.trim()
    if(!expression)return message('请填写表达式。')
    if(inputs.some(k=>!m.columns.has(k)||Number(m.columns.get(k).step?.slice(1)||0)>=Number(step.id.slice(1))))return message('请从上游字段中选择有效的版本和字段。')
    const depends=inputs.map(k=>{const {step,table,version,field}=m.columns.get(k);return {step,table,version,field}})
    commit({type:'map',ids:[mid(focus)],status:'pending',edit:{expression,depends}},'已修订映射，请重新核对相关路径')
    panel=''
   }
   if(type==='rules-ok'){
    const items={}
    m.rules(step).forEach((c,j)=>{
     const r=sel('[data-role="'+j+'"]').value;items[rid(step,j)]={role:r,ok:r!=='待查'}
    })
    commit({type:'rules',items},step.id+' 条件归属已更新，待查项保留')
    panel=''
   }
   if(type==='full-ok'){
    const p=currentPath()
    if(!p.full&&(!sel('#gtFull').checked||!p.l1||!p.l2||p.mismatch))return message('请先核实完整性。')
    commit({type:'full',id:mid(target),value:!p.full},p.full?'已撤销完整性标记':'已在草稿中标记完整')
   }
   if(type==='undo'&&undo.length){draft=undo.pop();notice='已撤销上一次标注';save(true);panel=''}
   if(type==='history'){
    const d=sel('#gtHistory')
    d.innerHTML='<div class="gt-heading"><b>本机草稿记录</b>'+btn('close','关闭')+'</div>'+([...draft.log].reverse().map(e=>'<p>'+h(e.title)+'</p><small>'+h(e.reviewer+' · '+e.view+' · '+e.time)+'</small>').join('')||'<p>尚未标注</p>');d.showModal();return
   }
   if(type==='close'){sel('#gtHistory').close();return}
   if(type==='reset'){
    if(!confirm('重置本次分析的本机草稿？只影响当前浏览器，可用撤销恢复。'))return
    undo.push(draft);draft=m.blank();pick(m.initial);save(true)
   }
   if(type==='export'){
    const payload={format:'CaK-GT-prototype-1',campaign:data.campaign,revision:data.preview,mode:'assisted_draft',published:false,reviewer:local.user,draft}
    const a=document.createElement('a');a.download='GT_campaign1_draft.json';a.href=URL.createObjectURL(new Blob([JSON.stringify(payload,null,2)],{type:'application/json'}));a.click();setTimeout(()=>URL.revokeObjectURL(a.href),2500);return
   }
   save();render()
   if(window.innerWidth<=960){
    if(['node','rule-node','row','source','rules','edit','full','mapping'].includes(type)){
     sel('.gt-detail').scrollIntoView({block:'nearest'})
    }else if(['target','field','return','switch','code','step','map-ok','rules-ok','full-ok','source-ok','source-unknown','unknown','apply'].includes(type)){
     sel('.gt-title').scrollIntoView({block:'start'})
    }
   }
  }
  root.onclick=e=>{const b=e.target.closest('button[data-do]');if(b)act(b.dataset.do,b.dataset.key)}
  root.oninput=e=>{
   if(e.target.id==='gtFind'){search=e.target.value;filter()}
   if(e.target.id==='gtUser'){local.user=e.target.value;save()}
  }
  root.onchange=e=>{
   const el=e.target
   if(guide>=0&&el.id!=='gtTable'){render();return}
   if(el.id==='gtTable'){table=el.value;search='';render()}
   if(el.id==='gtAdd'&&el.value){const field=sel('#gtDeps');field.value=lines(field.value+'\n'+el.value).join('\n');el.value=''}
   if(el.dataset.row||el.id==='gtAll'){
    const ids=el.dataset.row?[el.dataset.row]:m.rows.get(step.id).map(mid)
    for(const id of ids)el.checked?checked.add(id):checked.delete(id)
    for(const item of root.querySelectorAll('[data-row]'))item.checked=checked.has(item.dataset.row)
    sel('#gtAll').checked=checked.size===m.rows.get(step.id).length
    sel('#gtAll').indeterminate=checked.size>0&&!sel('#gtAll').checked
    const b=sel('[data-do=batch]');b.disabled=!checked.size;b.textContent='核对所选 ('+checked.size+')'
   }
  }
  if(opts.demo&&canDemo)guideTo(Math.min(6,Math.max(0,(Number(new URLSearchParams(location.search).get('scene'))||1)-1))|0);else load()
 }
 return {start,model,demo}
})()

'use strict';

// The review canvas and the campaign overlay use the same submission ranks.
function executionLayers(nodes,edges){
 const inputs=nodes.map(()=>[]),ranks=[],layers=[]
 for(const {src,dst} of edges)if(src<dst)inputs[dst].push(src)
 nodes.forEach((_,i)=>{
  ranks[i]=inputs[i].reduce((r,j)=>Math.max(r,ranks[j]+1),0)
  ;(layers[ranks[i]]??=[]).push(i)
 })
 return layers
}

// Follow value and row dependencies separately. A join key never becomes an
// amount merely because it is referenced in the step that selects the amount.
function fieldDag(all,steps,target,dag,overview){
 const identity=a=>JSON.stringify([a.step??null,a.version??a.table,a.field])
 const attrs=new Map(all.map(a=>[identity(a),a]))
 const positions=new Map(steps.map((s,i)=>[s.id,i]))
 const groups=[],index=new Map(),pairs=new Map(),seen=new Map()
 function group(key,props){
  if(!index.has(key)){
   const g={...props,id:groups.length,items:new Map(),level:0,role:0}
   index.set(key,g);groups.push(g)
  }
  return index.get(key)
 }
 function link(src,dst,role){
  if(src===dst)return
  const key=src+'-'+dst,old=pairs.get(key)
  if(!old||old.role<role)pairs.set(key,{src,dst,role})
 }
 if(overview){
  dag.nodes.forEach((n,i)=>group(i,{title:n.path.split('/').pop(),node:i,stage:n.stage}))
  for(const e of dag.edges)link(e.src,e.dst,0)
 }
 const pending=[{item:target,role:2}]
 let chosen
 while(pending.length){
  const {item,role,to}=pending.pop()
  const key=identity(item),a=attrs.get(key)
  const node=a?.node
  if(overview&&node==null)continue
  const unknown=!a&&(!!item.step||!item.table||item.table.startsWith('WORK.'))
  const g=overview?index.get(node):group(JSON.stringify([item.step,item.version,item.table,item.table?null:to?.id]),{
   title:item.version||item.table||'来源待核对',node,step:item.step,unknown,raw:!a
  })
  if(!to)chosen=g.id
  if(a&&!overview){g.node=node;g.raw=false;g.unknown=false}
  if(to)link(g.id,to.id,role)
  const visitKey=g.id+':'+key
  if((seen.get(visitKey)||0)>=role)continue
  seen.set(visitKey,role)
  g.role=Math.max(g.role,role)
  g.items.set(key,{a:a||item,role,unknown})
  if(!a)continue
  for(const cond of a.conditions||[]){
   for(const dep of cond.depends||[])pending.push({item:dep,role:1,to:g})
  }
  for(const dep of a.depends||[])pending.push({item:dep,role,to:g})
 }
 const edges=[...pairs.values()]
 let layers
 if(overview){
  layers=executionLayers(dag.nodes,dag.edges)
 }else{
  // Place external tables just above their first consumer, including exclusion lists.
  const parents=groups.map(()=>[])
  for(const e of edges)parents[e.dst].push(e.src)
  for(const g of [...groups].sort((a,b)=>(positions.get(b.step)??-1)-(positions.get(a.step)??-1))){
   for(const id of parents[g.id])groups[id].level=Math.max(groups[id].level,g.level+1)
  }
  const depth=Math.max(...groups.map(g=>g.level))
  layers=Array.from({length:depth+1},()=>[])
  for(const g of groups)layers[depth-g.level].push(g.id)
  for(const layer of layers){
   layer.sort((a,b)=>(groups[a].node??-1)-(groups[b].node??-1))
   const main=layer.findIndex(id=>groups[id].role===2)
   if(main>=0)layer.splice(Math.floor(layer.length/2),0,layer.splice(main,1)[0])
  }
 }
 layers.forEach((layer,i)=>layer.forEach(id=>{groups[id].level=i}))
 for(const g of groups)g.fields=[...g.items.values()].sort((a,b)=>b.role-a.role||Number(a.unknown)-Number(b.unknown))
 return {groups,edges,layers,chosen}
}

function drawFieldGraph(container,report,steps,initial=0,onSelect=null,editable=false,dag=null){
 const all=report.attributes
 const h=x=>String(x??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;')
 if(!all.length){container.textContent='未识别出字段，请核对输入结构。';return}
 const label=role=>['执行背景','关联与筛选','字段取值'][role]
 const stepById=new Map(steps.map(s=>[s.id,s]))
 const number=i=>String(i+1).padStart(2,'0')
 let chosen=initial,overview=false,scale=1,model,picked,field
 container.innerHTML=`<div class="fg-tools">
  <label>目标字段 <select aria-label="目标字段">${all.map((a,i)=>`<option value="${i}" ${i===chosen?'selected':''}>${h(a.version+'.'+a.field)}</option>`).join('')}</select></label>
  ${dag?`<div class="fg-switch"><button type="button" data-mode="focus">字段 DAG</button><button type="button" data-mode="all">执行全图</button></div>`:''}
  <div class="fg-scale"><button type="button" aria-label="缩小血缘图" data-scale="-1">−</button><button type="button" data-scale="0">适宽</button><button type="button" aria-label="放大血缘图" data-scale="1">＋</button></div>
 </div>
 <div class="fg-legend"><span class="val">字段取值</span><span class="cond">关联与筛选</span><span class="ctx">执行背景</span><small></small></div>
 <div class="fg-grid"><section class="fg-plot" tabindex="0" aria-label="字段依赖图"></section>
 <section class="fg-info" aria-label="当前节点详情"></section></div>`
 const find=s=>container.querySelector(s)
 const plot=find('.fg-plot'),info=find('.fg-info')
 const w=208,height=88,dx=228,dy=125
 let width,total
 function start(){
  model=fieldDag(all,steps,all[chosen],dag,overview)
  picked=model.chosen;field=0
  const {groups,layers}=model
  width=Math.max(...layers.map(l=>l.length))*dx+16
  total=layers.length*dy
  layers.forEach((layer,j)=>layer.forEach((id,k)=>{
   groups[id].x=width/2+(k-(layer.length-1)/2)*dx
   groups[id].y=16+j*dy
  }))
  container.querySelectorAll('[data-mode]').forEach(b=>b.setAttribute('aria-pressed',String((b.dataset.mode==='all')===overview)))
  find('.ctx').hidden=!overview
  find('.fg-legend small').textContent=groups.length+' 个节点 · '+model.edges.length+' 条依赖'
  fit();details()
  if(!overview)plot.scrollTop=plot.scrollHeight
 }
 function fit(){
  scale=Math.max(.68,Math.min(1,(plot.clientWidth-4)/width))
  paint();plot.scrollTo(Math.max(0,(width*scale-plot.clientWidth)/2),0)
 }
 function paint(){
  const {groups,edges}=model
  const colors=['#9baac1','#b47625','#594bd6']
  const incoming=groups.map(()=>[])
  for(const e of edges)incoming[e.dst].push(e.src)
  for(const ids of incoming)ids.sort((a,b)=>groups[a].x-groups[b].x)
  const paths=edges.slice().sort((a,b)=>a.role-b.role).map(({src,dst,role})=>{
   const a=groups[src],b=groups[dst],y=a.y+height
   const near=b.level===a.level+1
   const side=a.x+b.x<width?6:width-6
   const ids=incoming[dst],offset=ids.indexOf(src)-(ids.length-1)/2
   const endX=b.x+offset*Math.min(36,(w-28)/ids.length)
   const d=near?`M${a.x} ${y}V${y+16}H${endX}V${b.y-5}`:
    `M${a.x} ${y}V${y+9}H${side}V${b.y-12}H${endX}V${b.y-5}`
   return `<path d="${d}" fill="none" stroke="${colors[role]}" stroke-width="${role?1.9:1.2}" stroke-linejoin="round" marker-end="url(#fgArrow${role})"><title>${h(groups[src].title+' → '+groups[dst].title+' · '+label(role))}</title></path>`
  }).join('')
  const cards=groups.map(g=>{
   const primary=g.fields[0]?.a
   const val=g.fields.filter(f=>f.role===2).map(f=>f.a.field)
   const cond=g.fields.filter(f=>f.role===1).map(f=>f.a.field)
   const status=g.unknown?'待核对':g.raw?'输入':overview?number(g.node):g.step
   const name=val[0]||cond[0]||g.stage
   const expression=primary?.expression
   const hint=g.unknown?'来源待核对':overview?(primary?.version||'仅程序依赖'):expression&&expression.toUpperCase()!==primary.field?expression:g.raw?'外部输入':dag?.nodes[g.node]?.path.split('/').pop()||g.step
   const more=g.fields.length>1?' +'+(g.fields.length-1):''
   return `<button type="button" class="fg-node fg-r${g.role}" aria-pressed="${g.id===picked}" style="left:${g.x-w/2}px;top:${g.y}px;width:${w}px;height:${height}px" data-pick="${g.id}" title="${h([...new Set([g.title,...val,...cond,hint])].join(' · '))}">
    <span><em>${h(status)}</em>${h(g.title)}</span>
    <b>${more?`<em>${more}</em>`:''}${h(name)}</b>
    <code>${h(hint)}</code>
    <small>${g.id===model.chosen?'目标字段':label(g.role)}${val.length&&cond.length?' · 含条件':''}</small>
   </button>`
  }).join('')
  const markers=colors.map((color,i)=>`<marker id="fgArrow${i}" viewBox="0 0 10 10" refX="7" refY="5" markerWidth="5" markerHeight="5" orient="auto"><path d="M0 0L10 5L0 10Z" fill="${color}"/></marker>`).join('')
  plot.innerHTML=`<div style="position:relative;width:${width*scale}px;height:${total*scale}px;margin:auto;overflow:hidden"><div style="position:absolute;width:${width}px;height:${total}px;transform:scale(${scale});transform-origin:0 0"><svg width="${width}" height="${total}" aria-hidden="true"><defs>${markers}</defs>${paths}</svg>${cards}</div></div>`
  find('[data-scale="0"]').textContent='适宽 '+Math.round(scale*100)+'%'
 }
 function details(){
  const g=model.groups[picked],current=g.fields[field],a=current?.a,st=stepById.get(a?.step)
  const node=dag?.nodes[g.node]
  const select=g.fields.map((item,i)=>`<button type="button" data-item="${i}" class="fg-r${item.role}" aria-pressed="${i===field}">${h((overview?item.a.version+'.':'')+item.a.field)}${item.unknown?' 待核对':''}</button>`).join('')
  const rule=t=>`<div class="fg-rule"><code>${h(t.kind+' '+t.expression)}</code><small>${h(t.depends.map(d=>(d.version||d.table||'?')+'.'+d.field).join(' · '))}</small></div>`
  info.innerHTML=`<p class="fg-sub">${g.node!=null?number(g.node)+'　'+h(node?.path.split('/').pop()||g.step):'上游输入'}</p>
   <h3>${h(a?.version||g.title)}</h3>
   ${g.fields.length>1?'<div class="fg-items">'+select+'</div>':''}
   ${a?`<p class="fg-expr"><b>${h(a.field)}</b> · ${label(current.role)}</p><code>${h(a.expression||'')}</code>`:''}
   ${st?`<p class="path">${h(st.path)} · L${st.line}</p>`:''}
   ${editable&&g.node!=null?`<button type="button" class="link" data-click="toNode" data-id="${g.node}">定位 DAG 节点</button>`:''}
   ${!a?'<p>此脚本在执行图中，未识别到它对所选字段的上游贡献。</p>':current.unknown?'<p>来源待核对，请检查上游步骤或字段结构。</p>':!st?'<p>已追溯到本批次的输入边界。</p>':`
   ${a.depends.length?'<p class="fg-sub">直接取值来源</p>'+a.depends.map(d=>'<div><code>'+h((d.version||'?')+'.'+d.field)+'</code></div>').join(''):''}
   ${a.conditions.length?'<p class="fg-sub">本步骤的关联、筛选与分组</p>'+a.conditions.map(rule).join(''):''}
   <p class="fg-sub">原始 SAS</p><pre>${h(st.original.trim())}</pre>`}`
  info.scrollTop=0
 }
 find('select').onchange=e=>{chosen=+e.target.value;onSelect?.(all[chosen]);start()}
 container.onclick=e=>{
  const b=e.target.closest('button')
  if(!b)return
  const d=b.dataset
  if(d.mode){overview=d.mode==='all';start()}
  if(d.scale==='0')fit()
  else if(d.scale){
   const previous=scale,x=plot.scrollLeft+plot.clientWidth/2,y=plot.scrollTop+plot.clientHeight/2
   scale=Math.max(.35,Math.min(1.7,scale+Number(d.scale)*.1));paint()
   plot.scrollTo(x*scale/previous-plot.clientWidth/2,y*scale/previous-plot.clientHeight/2)
  }
  if(d.pick!=null){
   find('.fg-node[aria-pressed="true"]').setAttribute('aria-pressed','false')
   picked=+d.pick;field=0;b.setAttribute('aria-pressed','true');details()
  }
  if(d.item!=null){field=+d.item;details()}
 }
 start()
}

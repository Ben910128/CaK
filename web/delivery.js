'use strict'
const deliveryNames={campaign:'Campaign Migration Package',attribute:'Attribute Knowledge Package'}
function deliveryView(){
 const info=K.delivery,entries=Object.entries(K.campaigns),draft=kmode==='draft',empty=!entries.length
 const blocked=empty||!info.eligible||!!info.submitted
 const bundle=(type,title,body,links)=>'<section class="dlpack '+type+'"><small>'+deliveryNames[type]+'</small><h2>'+title+'</h2><p>'+body+'</p><div class="row">'+links.map(([n,name])=>B('stage',name,'link',n)).join('')+'</div>'+
 '<footer>'+B('k-deliver', '下载 '+(draft?'草稿 ':'')+'ZIP','main',type,empty)+'<span class="muted">含离线浏览页</span></footer></section>'
 app.innerHTML=header()+'<main class="kw delivery"><div class="intro"><div class="grow"><h1>知识交付 <small>Knowledge Delivery</small></h1><p class="muted">'+(draft?'当前 Campaign 使用工作台 DAG，其余使用已保存的草稿或推荐顺序。':'仅使用各 Campaign 最新且校验通过的已发布基线。')+'未运行 SAS。</p></div>'+
 '<select id="kMode" aria-label="分析版本">'+option('draft',kmode,'项目草稿预览')+option('published',kmode,'最新已发布基线')+'</select>'+B('k-about','分析范围','')+'</div>'+
 (empty?'<p class="dlwarn">这个范围还没有可交付的 Campaign。可以切换到项目草稿预览，或先在执行 DAG 中确认基线。</p>':'')+
 '<div class="dlstats">'+[[entries.length,'Campaign'],[info.kept,'属性使用'],[K.templates.length,'模板'],[K.instances.length,'属性实例'],[info.linked,'已确认关联']].map(([n,k])=>'<div><b>'+n+'</b>'+k+'</div>').join('')+'</div>'+
 '<div class="dlgrid">'+bundle('campaign','Campaign 迁移包','每个 Campaign 独立保留执行入口与入选源码，附文件执行顺序、宏变量、标准化 SAS、表和字段血缘及筛选规则。',[[3,'执行 DAG'],[4,'标准化 SAS'],[5,'字段血缘']])+
 bundle('attribute','属性知识包','按实例查看业务定义、参数、代码块和使用位置。附模板、目录匹配、冲突清单和已确认映射。',[[6,'属性发现'],[7,'模板归纳'],[8,'属性匹配']])+'</div>'+
 '<div id="dlStatus" role="status"></div><section class="dlreview"><div class="intro"><h2 class="grow">交付前核对</h2><span class="muted">快照 '+esc(info.snapshot.slice(0,12))+'</span></div>'+
 '<div class="row">'+pill(info.gaps+' 项分析提示',info.gaps?'warn':'ok')+pill(info.conflicts+' 对候选冲突',info.conflicts?'warn':'ok')+pill(info.folded+' 项已折叠')+pill(Object.keys(K.excluded).length+' 个 Campaign 未纳入')+'</div>'+
 '<p>待审核　'+info.pending.map((n,j)=>B('stage',stages[5+j]+' '+n,'link',6+j)).join('　')+'</p>'+
 '<div class="intro dlsubmit"><div class="grow"><b>Attribute Management Platform</b><p class="muted">'+(draft?'草稿仅供预览。提交需使用已发布基线并逐项确认属性、模板和匹配。':info.submitted?'已提交至本机收件箱 · '+esc(info.submitted):info.eligible+' 项可提交 · 仅包含确认关联和确认新建，平台端另行审核。')+'</p></div>'+B('k-deliver-open',info.submitted?'已提交本机收件箱':'提交至 AMP 本机收件箱','',null,blocked)+'</div></section>'+
 '<p class="muted">解压后打开 index.html。交付包可能包含未脱敏源码、宏值及审核记录，请按内部资料管理。</p></main>'
 $('#kMode').onchange=e=>safe(async()=>{kmode=e.target.value;K=null;kp={};kstage=0;await knowledgeView()})
}
async function deliveryAction(action,id){
 const info=K.delivery
 if(action==='k-deliver-open')return modal('提交至 AMP 本机收件箱',
 '<p>将提交 '+info.linked+' 项关联、'+(info.eligible-info.linked)+' 项新建建议。提交会记录姓名与版本。AMP 需连接本机收件箱才能查看，不会自动发布。</p>'+
 grid(['实例','名称','决定','目录编码'],K.instances.filter(i=>i.ready&&i.review?.confirmed&&['link','new'].includes(i.review.edit.action)).map(i=>row([esc(i.id),esc(i.name),kl(i.review.edit.action),esc(i.review.edit.code)]))),reviewControls('k-deliver-send','确认提交'),true)
 if(action==='k-deliver-send'){
  await api('submit',{ticket:K.ticket,mode:kmode,batch:info.batch,actor})
  return reloadK('已提交至本机收件箱')
 }
 const status=$('#dlStatus')
 status.textContent='正在校验项目版本并生成 '+deliveryNames[id]+' …'
 try{
  const res=await fetch('/api',{method:'POST',headers:{'X-Review':$('meta[name=review]').content,'Content-Type':'application/json'},body:JSON.stringify({action:'delivery',kind:id,campaign:C,ticket:K.ticket,snapshot:info.snapshot,...requestK()})})
  if(!res.ok)throw Error((await res.json()).error)
  const blob=await res.blob()
  if(blob.type!=='application/zip')throw Error('未收到 ZIP 文件')
  const a=document.createElement('a')
  a.href=URL.createObjectURL(blob)
  a.download=deliveryNames[id].replaceAll(' ','_')+'_'+kmode+'_'+info.snapshot.slice(0,8)+'.zip'
  a.click();setTimeout(()=>URL.revokeObjectURL(a.href),30000)
  status.textContent='已生成 '+a.download+' · '+Math.ceil(blob.size/1024)+' KB'
 }catch(e){status.textContent='生成失败 · '+e.message}
}
'use strict';
const intakeButton=(action,label,style='plain',id='')=>B('intake-'+action,label,style,id)
const intakePassword=()=>'<label>本次 SFTP 密码<input type="password" id="remotePass" autocomplete="off" required placeholder="请输入本次登录密码"></label>'
function takePassword(){
 const p=$('#remotePass'),value=p.value
 if(!value)throw Error('请输入本次 SFTP 登录密码')
 p.value=''
 return value
}
function intakeRoot(r={}){
 return `<div class="rootRow">
 <input type="checkbox" aria-label="启用" ${r.enabled!==false?'checked':''}>
 <select aria-label="类型">${[['code','Campaign 代码'],['macros','公共 Macro'],['includes','Include / Libname'],['logs','本地同步日志']].map(([v,t])=>option(v,r.kind,t)).join('')}</select>
 <input aria-label="目录别名" placeholder="唯一别名" value="${esc(r.name)}">
 <input aria-label="绝对路径" placeholder="绝对路径" value="${esc(r.path)}">
 ${intakeButton('remove','移除')}</div>`
}
function intakeForm(){
 return {host:$('#remoteHost').value,user:$('#remoteUser').value,port:$('#remotePort').value,fingerprint:$('#hostPin').value.trim(),export:$('#remoteExport').value,
 roots:[...document.querySelectorAll('.rootRow')].map(el=>{
 const [enabled,kind,name,path]=el.children
 return {enabled:enabled.checked,kind:kind.value,name:name.value,path:path.value}
 })}
}
function environmentView(s){
 modal('环境设置 · 当前项目',`<section class="intake"><div class="intakeLine">
 <label>SFTP 主机<input id="remoteHost" value="${esc(s.host)}"></label>
 <label>端口<input type="number" id="remotePort" value="${esc(s.port)}"></label>
 <label>用户名<input id="remoteUser" value="${esc(s.user)}"></label>${intakePassword()}</div>
 <label>服务器 SHA256 指纹（已配置 known_hosts 可留空）<input id="hostPin" spellcheck="false" placeholder="SHA256:…" value="${esc(s.fingerprint)}"></label>
 <p class="muted">仅使用账号和密码登录，每次连接后需重新输入。服务器指纹用于核实服务器身份，请向管理员独立确认。</p>
 <p id="testStatus" role="status"></p>
 <label>SAS 与 SFTP 共用的 Metadata 输出目录<input id="remoteExport" value="${esc(s.export)}" placeholder="/home/user/cak"></label>
 <h3>来源目录</h3><p>勾选启用。代码和本地日志根目录下一级应为「9 位 ID + 活动名称」。公共资源直接指定所在目录。</p>
 <div id="rootList">${(s.roots.length?s.roots:[{}]).map(intakeRoot).join('')}</div>
 ${intakeButton('add','＋ 增加根目录')}</section>`,
 intakeButton('test','测试连接')+intakeButton('save','保存设置','main'),true)
}
function startView(env,id=''){
 modal('按 Campaign ID 分析',`<section class="intake">
 <p>从启用的代码根目录查找活动，递归同步 SAS、INC 和 LOG，并合并本地同步日志。刷新时会归档已移除的托管文件。</p>
 <div class="intakeLine"><label>Campaign ID<input id="remoteId" minlength="9" maxlength="9" pattern="[A-Za-z0-9]{9}" value="${esc(id)}" placeholder="A1B2C3D4E"></label>${intakePassword()}</div>
 <label><input type="checkbox" id="remoteForce"> 重新读取所有文件</label>
 <div id="matches"></div><h3>已同步的活动</h3>
 ${Object.entries(env.campaigns).filter(([key])=>/^[A-Za-z0-9]{9}$/.test(key)).map(([key,obj])=>`<div class="item">${intakeButton('pick',esc(key),'link',key)} ${esc(obj.path)}<br><small>${esc(obj.time)}</small></div>`).join('')||'暂无记录'}
 </section>`,intakeButton('env','环境设置')+intakeButton('lookup','只查目录')+intakeButton('sync','同步并分析','main'))
}
function folderView(){
 const groups=new Map()
 for(const f of X.files){
 const dir=f.path.slice(('campaigns/'+C+'/').length).split('/').slice(0,-1).join('/')||'.'
 if(!groups.has(dir))groups.set(dir,[])
 groups.get(dir).push(f)
 }
 modal('目录视图 · '+C,`<section class="intake"><p>每组只操作该目录直属的 SAS 文件。已有执行顺序保留，新选脚本按目录顺序追加到末尾。应用后可撤销。</p>
 ${[...groups].map(([folder,files])=>`<details class="item" open><summary><b>${esc(folder)}</b> · ${files.length} 个脚本</summary>
 <label><input type="checkbox" class="chooseFolder" ${files.every(f=>D.order.includes(f.path))?'checked':''}> 选择本组</label>
 ${files.map(f=>`<div><label><input type="checkbox" class="chooseFile" value="${esc(f.path)}" ${D.order.includes(f.path)?'checked':''}> ${esc(basename(f.path))}</label>
 ${f.obsolete?pill('旧版本','warn'):pill(f.reason)} ${f.ambiguous?pill('同名日志待核实','warn'):''}
 <small>${esc(f.modified)}</small>
 ${f.logs.flatMap(l=>l.sources.map(path=>B('source',esc(path)+' · '+esc(l.status),'link',path))).join('')}
 ${(f.ambiguous||[]).map(path=>B('source',esc(path),'link',path)).join('')}</div>`).join('')}</details>`).join('')}</section>`,
 intakeButton('apply','应用并重算 DAG','main'),true)
}
function schemaView(){
 const enabled=!!document.documentElement.dataset.cak
 modal('表结构 · '+C,`<section class="intake">
 <p>WRK、OUT、SEN 采集全库。公共表复用同一逻辑表的结构。WORK 仅显示静态推断。差异按最后一次写入计算。</p>
 <input type="search" id="schemaSearch" placeholder="查找表、字段或标签">
 ${X.schema.map(t=>`<details class="item schemaItem" ${t.table==='WRK.BASE'?'open':''}>
 <summary><b>${esc(t.table)}</b> ${pill(t.status,t.columns.length?'ok':'warn')} ${t.source&&t.source!==t.table?'来自 '+esc(t.source):''} · 采集 ${t.columns.length} 列 · 推断 ${t.inferred.length} 列
 ${t.onlyPhysical.length+t.onlyCode.length?pill('有差异','warn'):''}</summary>
 ${t.onlyPhysical.length?'<p>仅物理表中存在 '+chips(t.onlyPhysical)+'</p>':''}
 ${t.onlyCode.length?'<p>仅代码中存在 '+chips(t.onlyCode)+'</p>':''}
 ${t.columns.length?grid(['序号','字段','Label','类型','长度','Format','Informat'],t.columns.map(f=>row([f.varnum,f.name,f.label,f.type,f.length,f.format,f.informat].map(esc)))):''}
 ${t.inferred.length?'<p>静态推断 '+chips(t.inferred)+'</p>':''}</details>`).join('')||'<p>未识别到表，请核对宏变量或脚本范围。</p>'}
 ${enabled?'<label>额外全库采集的 Campaign Libref（可选）<input id="extraLib" placeholder="多个名称用空格分隔"></label><label><input type="checkbox" id="refreshShared"> 重新采集已缓存的公共表</label>':''}</section>`,
 enabled?intakeButton('receive','导入已有结果')+intakeButton('prepare','生成采集 SAS','main'):'',true)
}
function receiveView(req){
 modal('导入 Metadata · '+C,`<section class="intake">
 ${req?`<p>先自行分配 Libref，再在同一 SAS 会话执行以下程序。只导出列信息。</p>
 <p>全库 ${chips(req.full)} 公共表 ${chips(req.shared)}</p>
 ${req.unresolved.length?'<p class="notice warn">未解析的宏变量可能影响采集范围 '+chips(req.unresolved)+'</p>':''}
 <p>本地程序 <code>${esc(req.file)}</code></p><p>远端结果 <code>${esc(req.path)}</code></p>
 <details open><summary>查看采集程序</summary><pre>${esc(req.sas)}</pre></details>`:'<p>只接受当前草稿最近一次采集程序生成的 CSV。</p>'}
 <div class="intakeLine">${intakePassword()}${intakeButton('fetch','从 SFTP 取回','main')}</div>
 <div class="intakeLine"><label>或选择本地 CSV<input type="file" id="localColumns" accept=".csv"></label>${intakeButton('import','导入 CSV')}</div></section>`,intakeButton('schema','返回表结构'),true)
}
async function intakeAction(action,id){
 const b=intakeButton
 switch(action){
 case 'env':return environmentView((await api('env')).settings)
 case 'add':$('#rootList').insertAdjacentHTML('beforeend',intakeRoot());return
 case 'remove':return
 case 'test':{
 $('#testStatus').textContent=''
 const password=takePassword()
 notify('正在测试 SFTP 连接…')
 const r=await api('connection',{password,settings:intakeForm()})
 notify('')
 $('#testStatus').textContent='账号登录及 SFTP 通道正常，已检查 '+r.checked+' 个远端目录。请保存设置。'
 return
 }
 case 'save':return startView(await api('configure',{settings:intakeForm()}))
 case 'start':{
 const env=await api('env')
 return env.settings.host?startView(env):environmentView(env.settings)
 }
 case 'pick':$('#remoteId').value=id;$('#matches').innerHTML='';return
 case 'lookup':case 'sync':case 'choice':{
 if(dirty)throw Error('请先保存当前 DAG 草稿')
 const cid=$('#remoteId').value.trim(),force=$('#remoteForce').checked
 if(!/^[A-Za-z0-9]{9}$/.test(cid))throw Error('Campaign ID 须为 9 位英文字母或数字')
 notify('正在读取来源，请稍候…')
 const r=await api(action==='lookup'?'lookup':'sync',{id:cid,password:takePassword(),choice:id,force})
 if(r.candidates){
 $('#matches').innerHTML='<p>请选择来源。请重新输入本次密码。</p>'+ (r.candidates.map(m=>b('choice',esc(m.root+' · '+m.path),'link',m.path)).join('<br>')||'没有匹配目录')
 return notify('')
 }
 const target=new URL(r.task.review_url,location.origin)
 handoff.set('task',r.id);handoff.set('review',r.campaign)
 history.replaceState(null,'',target.pathname+target.search)
 await home()
 return notify('同步完成 · 更新 '+r.changed+'，未变 '+r.unchanged+'，归档 '+r.retired+'，日志 '+r.logs)
 }
 case 'tree':return folderView()
 case 'apply':{
 const files=[...document.querySelectorAll('.chooseFile:checked')].map(e=>e.value)
 return edit(d=>{
 d.order=d.order.filter(k=>files.includes(k)).concat(files.filter(k=>!d.order.includes(k)))
 d.constraints=d.constraints.filter(pair=>pair.every(k=>files.includes(k)))
 })
 }
 case 'schema':return schemaView()
 case 'prepare':case 'receive':case 'fetch':case 'import':{
 if(dirty)throw Error('请先保存当前 DAG 草稿，再采集或导入')
 const options={ticket:X.ticket,preview:X.preview}
 if(action==='prepare')return receiveView(await api('prepare',{...options,extra:$('#extraLib').value,force:$('#refreshShared').checked}))
 if(action==='receive')return receiveView()
 if(action==='import'){
 const file=$('#localColumns').files[0]
 if(!file)throw Error('请选择 CSV 文件')
 options.csv=await file.text()
 }else options.password=takePassword()
 notify('正在核对采集结果…')
 const result=await api(action,options),c=C
 project=await api('project');clearSession();dialog.close();await openCampaign(c,3);schemaView()
 return notify('已导入 '+result.tables+' 张表、'+result.columns+' 列'+(result.missing.length?'，缺少 '+result.missing.join('、'):'')+(result.absent.length?'，未返回 '+result.absent.join('、'):''))
 }
 }
}
document.addEventListener('click',e=>{
 const btn=e.target.closest('[data-click="intake-remove"]')
 if(btn)btn.closest('.rootRow').remove()
})
document.addEventListener('change',e=>{
 const el=e.target
 if(el.matches('.chooseFolder'))el.closest('details').querySelectorAll('.chooseFile').forEach(f=>f.checked=el.checked)
 if(el.matches('.chooseFile')){
 const group=el.closest('details'),all=group.querySelector('.chooseFolder')
 all.checked=!group.querySelector('.chooseFile:not(:checked)')
 all.indeterminate=!all.checked&&!!group.querySelector('.chooseFile:checked')
 }
})
document.addEventListener('input',e=>{
 if($('#testStatus'))$('#testStatus').textContent=''
 if(e.target.id==='remoteId')$('#matches').innerHTML=''
 if(e.target.id==='schemaSearch')document.querySelectorAll('.schemaItem').forEach(el=>{el.hidden=!el.textContent.toLowerCase().includes(e.target.value.trim().toLowerCase())})
})

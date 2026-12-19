'use strict';
const $ = id => document.getElementById(id);
const localFile = location.protocol === 'file:';
const demoUrl = 'designs/BOM-A6.png';
const stem = file => file.name.replace(/\.[^.]+$/, '');
const validSheet = file => /\.(xlsx|csv|json)$/i.test(file.name);
const validFile = file => /\.(png|jpe?g|bmp|tiff?)$/i.test(file.name);
const output = path => 'output/' + path.split('/').map(encodeURIComponent).join('/');
let source = null, sourceUrl = '', result = null;
$('offline').hidden = !localFile;
if(!localFile)fetch('/api/health',{cache:'no-store'}).then(r=>r.json()).then(info=>{
  if(info.stock_v1)return;
  $('offline').hidden=false;
  $('offline').replaceChildren('当前窗口连接到旧版本。请双击「启动.bat」进入新版，或 ',
    link('打开本机新版工作台 ↗','http://127.0.0.1:2929/'));
}).catch(()=>{});

function setMode(batch) {
  $('singleTab').setAttribute('aria-pressed', !batch);
  $('batchTab').setAttribute('aria-pressed', batch);
  $('batch').hidden = !batch;
  $('single').hidden = batch;
}
$('singleTab').onclick = () => setMode(false);
$('batchTab').onclick = () => setMode(true);
$('libraryLink').onclick = () => { $('library').open = true; };

async function api(route, data) {
  if (localFile) throw Error('请双击「启动.bat」，在自动打开的页面中生成文件。');
  if(route==='one'){
    const version=await fetch('/api/health',{cache:'no-store'}).then(r=>r.json());
    if(!version.stock_v1)throw Error('当前服务仍是旧版，请双击「启动.bat」并在新打开的页面出稿。');
  }
  let response;
  try {
    response = await fetch('/api/' + route, {
      method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)
    });
  } catch {
    throw Error('本机服务未连接，请双击「启动.bat」重新启动。');
  }
  if (!response.headers.get('Content-Type')?.includes('application/json')) {
    throw Error('出稿服务不可用，请重新启动。');
  }
  const body = await response.json();
  if (!body.ok) throw Error(body.error || '生成失败，请检查设计稿和参数。');
  return body;
}

function asData(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result.split(',')[1]);
    reader.onerror = () => reject(Error('无法读取设计稿。'));
    reader.readAsDataURL(file);
  });
}

function spec() {
  return {id:$('itemId').value.trim(), material:$('mat').value.trim()||$('paperType').value.trim(),
    paper_type:$('paperType').value.trim(),gsm:$('gsm').value.trim(),thickness_mm:$('thickness').value.trim(),
    w_mm:$('wMm').valueAsNumber,h_mm:$('hMm').valueAsNumber,bleed_mm:$('bleed').value===''?'':$('bleed').valueAsNumber};
}
function showMessage(message='', error=false) {
  $('message').classList.toggle('error',error);
  $('message').textContent = message;
}
function checkImage() {
  const {w_mm:w,h_mm:h} = spec();
  const {naturalWidth:x,naturalHeight:y} = $('preview');
  $('warning').textContent = '';
  $('make').disabled = false;
  if (!source || result || !x || !y || !(w>0 && h>0)) return;
  const dpi = Math.round(Math.max(x*25.4/w,y*25.4/h)*100)/100;
  $('fileInfo').textContent = x+' × '+y+' px · 约 '+dpi+' PPI · 点击更换';
  const notes = [];
  if (Math.abs(x*h-y*w) > Math.max(w,h)+1e-6) {
    $('make').disabled = true;
    notes.push('原稿与成品比例不符，已暂停。按当前宽度，等比高度约为 '+(w*y/x).toFixed(3)+' mm。');
  }
  if(!$('singleAI').checked && singleMin && Math.max(x*25.4/w,y*25.4/h)+1e-7<Number(singleMin)){
    $('make').disabled=true;
    notes.push('未达到尺寸表要求的 '+singleMin+' PPI，请换高清原稿或核对尺寸。');
  } else if (!singleMin && dpi < 300) notes.push(Math.max(w,h)>=500?'大幅面请按观看距离与制作方核对有效分辨率。':'原稿低于 300 PPI，请核对印刷清晰度。');
  $('warning').textContent = notes.join(' ');
}

function refresh() {
  const {w_mm:w,h_mm:h,bleed_mm:b,material,id} = spec();
  $('downloads').hidden = !result;
  if(!result) clearProof($('singleProof'));
  $('make').hidden = !!result;
  $('previewTitle').textContent = result ? '印刷稿预览' : source ? '原稿预览' : '示例预览';
  $('badge').textContent = source ? (result ? result.filename : source.name) : '主舞台导视牌';
  const src = result ? output(result.png) : sourceUrl || 'thumbs/BOM-A6.png';
  const img = $('preview');
  if (img.getAttribute('src') !== src) {
    img.hidden = false;
    $('fallback').hidden = true;
    img.src = src;
  }
  img.alt = $('badge').textContent;
  $('summary').textContent = w && h ? '成品 '+w+' × '+h+' mm' : '请填写成品尺寸';
  $('detail').textContent = [material,result?'四边各出血 '+result.bleed_mm+' mm · 裁切线 '+result.mark+' mm':Number.isFinite(b)?'四边各出血 '+b+' mm':'按幅面和材质估算出血',singleMin?'最低 '+singleMin+' PPI':'',result?.filename||id].filter(Boolean).join('  ·  ');
  checkImage();
}
$('preview').onload = checkImage;
$('preview').onerror = () => {
  $('preview').hidden=true;
  $('fallback').hidden=false;
  $('fallback').textContent = result ? '预览加载失败，请打开 PDF 核对' : '浏览器无法预览此图，生成后可查看印刷稿';
};
function invalidate() {
  result = null;
  showMessage();
  refresh();
}
function setSource(file,url) {
  if (sourceUrl.startsWith('blob:')) URL.revokeObjectURL(sourceUrl);
  source = file;
  sourceUrl = url;
  $('fileName').textContent = file ? file.name : '拖入设计稿，或点击选择';
  $('fileInfo').textContent = file ? '点击更换设计稿' : '支持 PNG、JPG、BMP、TIFF';
  invalidate();
}
function choose(file) {
  if (!file) return;
  if (!validFile(file)) return showMessage('请选择 PNG、JPG、BMP 或 TIFF 图片。',true);
  $('itemId').value = stem(file).replace(/[^\p{L}\p{N}_ .()-]/gu,'-').trim().slice(0,48);
  const preset = $('preset').value;
  if (!source && preset && !userSheet && ![...library,...sampleSpecs].some(sp=>sp.id.toLowerCase()===$('itemId').value.toLowerCase())) {
    applyPreset(preset);
  } else matchSpec();
  setSource(file,URL.createObjectURL(file));
  if(userSheet) autoSingle();
}
let userSheet=null, singleMin=null;
const sheetFiles=new WeakMap();
function normalizeSheet(rows){
  if(!Array.isArray(rows)||!rows.length) throw Error('尺寸表为空，请先填入物料。');
  const seen=new Set();
  return rows.map((row,i)=>{
    const id=String(row?.id??'').trim();
    const key=id.toLowerCase();
    if(!id) throw Error('尺寸表第 '+(i+1)+' 项缺少物料编号。');
    if(seen.has(key)) throw Error('尺寸表中的物料编号重复：'+id+'。');
    seen.add(key);
    return {...row,id,material:row.material||row.paper_type||''};
  });
}
// 优先用完整编号。允许“编号_终稿”和唯一的物料名称，多个候选时停止。
function forImage(rows,file,onlyImage=true){
  const key=stem(file).trim().toLowerCase();
  const exact=rows.find(row=>row.id.toLowerCase()===key);
  if(exact)return exact;
  if(onlyImage && rows.length===1)return rows[0];
  const parts=key.split(/[\s_·（）()【】]+/u);
  const hits=rows.filter(row=>String(row.name||'').trim().toLowerCase()===key ||
    parts.includes(row.id.toLowerCase()) || key.startsWith(row.id.toLowerCase()+'_'));
  return hits.length===1?hits[0]:null;
}
function noMatch(file){
  return file.name+' 无法唯一匹配这份表。请核对配套尺寸表，或将图片命名为表内物料编号。';
}
// 文件名相同不能证明是示例。只有两端都与发布时的文件逐字节一致，才可恢复旧稿的随附参数。
const demoArtHashes=new Map(Object.entries({
  "835114e4e0391f2b2a1925e7d36fde9515b3f8cd83d22be6c5aa5fd996a15be2": "RE-01",
  "ec3154146406f65402f46a4c68d89dab3db594db04b3ce550308d2ea9240bd59": "RE-02",
  "bec0a3c9bd1a1024da75cc5072c2625174f5b4b30f67314045bfa3978761e758": "RE-03",
  "6063e645823c789e3d95eab16b763da3e303969dc43dcde3a0c1fd95e7aa9735": "RE-04",
  "a84dd947970b97894c3044cf2b77231f48ef573d8fdcb91932d71381052d3666": "RE-05",
  "5d8b15f23e78399096eac232764aa8502dcf281d819f3abffa4c76b419c658ee": "RE-06"
}));
const demoSheetHashes=new Set([
  '1a7ddf93e3d781ff6bb0d54cfe47f02c4d4cc9ea541c1fc486198f302545eae2',
  '6841cb63be75a2b50850c6221e26771a54a97349d1e1d560bbd94367694bb4f8',
  '37d2ea093de2b7352d95a476eb23c86012d032c7514544500d4a9cdab214578c',
  'c6261035f24e15a0ec0ad7bd4f8dd0afd1cbf3ae12e28c09c76fe9e5ce7b1673',
  '0eb4e0718083de554f834d89af69d0acde6eb1895460042e6a8bb934110f1cd9',
  '74ffe583f45d8dd70e8c7ae08c1dfda55e1ffd70497cffa43cf7084ef071e9a6',
  '08132c55c8aecce42420d5720ad79f26bc1dbd6090de74a6a8bfce2479d0ac9d',
  '3813ab07d156e36a1101df4edee344c2ec6402e50763334dd48704f2e4b3bfc8',
  'dbcd7726ef4947967e11cb5f0eed4ca9082219ee4cc4d057207dea2110f5873b',

  '9d68c5d938352b55aefc3332ea2c08a2be0fabe53ce8c580d419f14e2b6df3f7', // 尺寸表.json
  'c9fafa9dfa14388cc61ab5961619550dd9af0196bd09708cf3bb6308c82eb05a', // 01-全场物料.csv
  'eadecbb1b00f09a96737df3fc958d1fb95d45f09ca1838428422eda8f680a7e5', // 01-全场物料.xlsx
  'eb8bd59c2d3254ea6d6864fc774303673f97e22263cf46b7f59a572d5b18bd47', // 02-入口门头.csv
  '82f55a4a8c5c9693e14bd96bb4f1f701a5ac1e46294be2bb5e4dde75b8ff2ad4', // 02-入口门头.xlsx
  'ce71c318dee727371c254614fdc2c812a1851cd6fd030175715859caa1fa00a3', // 03-舞台签到与展墙.csv
  '35d6b9fb850d0e409f0fe2c651161359106384516247853d8eaa75593f249cfb', // 03-舞台签到与展墙.xlsx
  'd78c92263ca11929b1bb5d1620e8e629bc3c45805a7ba522220543a19a292377', // 04-现场导视.csv
  'ae58ac73884473222783b187476b932afbf5f2b979cdf491e5321d7535b93e86', // 04-现场导视.xlsx
]);
async function fingerprint(file){
  const hash=await crypto.subtle.digest('SHA-256',await file.arrayBuffer());
  return Array.from(new Uint8Array(hash),b=>b.toString(16).padStart(2,'0')).join('');
}
async function pairedDemo(files,sheet){
  if(!sheet || !crypto.subtle || !files.length || files.length>sampleSpecs.length ||
     files.some(f=>!(f instanceof File) || f.size>1048576 || !/\.png$/i.test(f.name)))return null;
  if(!demoSheetHashes.has(await fingerprint(sheet)))return null;
  const rows=[];
  for(const file of files){
    const id=demoArtHashes.get(await fingerprint(file));
    const row=sampleSpecs.find(r=>r.id===id);
    if(!row || rows.includes(row))return null;
    rows.push(row);
  }
  return rows;
}
function demoNotice(sheet){
  return '仅供试用。'+sheet.name+' 不含这组原稿，已自动使用「江岸回声」配套示例参数。所选表未改动。';
}
function requireSpec(sp){

  if(typeof sp.material!=='string'||!sp.material.trim())throw Error('请在尺寸表补充材质。');
  if([sp.w_mm,sp.h_mm].some(n=>!Number.isFinite(Number(n))||Number(n)<=0))throw Error('请在尺寸表填写成品宽高（毫米）。');
}
function verifiedOutput(data,sp){
  if(data.edge_ai?.marks?.count!==8||!data.edge_ai.marks.model)throw Error('缺少裁切线渲染复核，请重新生成。');
  if(!data.edge_ai?.model||data.edge_ai?.methods?.length!==4)throw Error('缺少四边 AI 分析结果，请更新工作台后重试。');
  if(!data.verified||data.id!==sp.id||!data.filename.startsWith(sp.id+'_')||!data.filename.endsWith('_印刷稿.pdf')||data.pdf.split('/').pop()!==data.filename)throw Error('成品校验未通过，请重启工作台。');
  return data;
}
async function autoSingle(){
  if(!source||!userSheet||$('controls').disabled)return;
  const art=source,rows=userSheet,sheet=sheetFiles.get(rows);
  const matched=forImage(rows,art);
  const row=matched || (await pairedDemo([art],sheet))?.[0];
  if(source!==art || userSheet!==rows)return;
  if(!row){
    setDimensions(null);
    invalidate();
    $('matchStatus').textContent=noMatch(source);
    return;
  }
  $('itemId').value=row.id;
  setDimensions(row);
  $('preset').value='';
  $('matchStatus').textContent=(!matched?demoNotice(sheet):userSheet.length===1?'采用尺寸表唯一一行':'已匹配尺寸表')+' · '+row.id+' '+(row.name||'');
  invalidate();
  try{requireSpec(row)}catch(err){return showMessage(err.message,true)}
  return generateSingle(row);
}
async function readSheet(file){
  if(file.size>4194304)throw Error('尺寸表超过 4 MB，请仅保留物料行。');
  const kind=file.name.split('.').pop().toLowerCase();
  if(localFile && kind==='json')return JSON.parse(await file.text());
  const {items}=await api('sheet',{kind,file:await asData(file)});
  return items;
}
const sampleSpecs=[{"id": "RE-01", "name": "春日音乐节海报", "w_mm": 210, "h_mm": 297, "bleed_mm": 3, "material": "157g铜版纸"}, {"id": "RE-02", "name": "签到台卡", "w_mm": 148, "h_mm": 105, "bleed_mm": 3, "material": "300g白卡"}, {"id": "RE-03", "name": "嘉宾名牌", "w_mm": 90, "h_mm": 55, "bleed_mm": 3, "material": "300g铜版纸"}, {"id": "RE-04", "name": "桌号牌", "w_mm": 80, "h_mm": 80, "bleed_mm": 3, "material": "300g白卡"}, {"id": "RE-05", "name": "工作证", "w_mm": 55, "h_mm": 85, "bleed_mm": 3, "material": "PVC卡"}, {"id": "RE-06", "name": "主舞台导向牌", "w_mm": 210, "h_mm": 105, "bleed_mm": 3, "material": "5mm雪弗板"}];
function fillStock(sp,reset){
  const material=String(sp?.material||'');
  const defaults={
    paperType:sp?.paper_type??material.match(/^(?:[\d.]+\s*(?:gsm|g\/m[²2]|g|克)\s*)?([^0-9]+纸|白卡|黑卡)$/i)?.[1]??'',
    gsm:sp?.gsm??material.match(/([\d.]+)\s*(?:gsm|g|克)/i)?.[1]??'',
    thickness:sp?.thickness_mm??material.match(/([\d.]+)\s*(?:mm|毫米)/i)?.[1]??''
  };
  for(const [id,value] of Object.entries(defaults)){
    const field=$(id);
    if(reset||!field.value||field.value===field.dataset.suggested)field.value=value;
    field.dataset.suggested=String(value);
  }
}
function setDimensions(sp){
  singleMin=sp?.min_ppi||null;
  $('wMm').value=sp?.w_mm??'';
  $('hMm').value=sp?.h_mm??'';
  $('bleed').value=sp?.bleed_mm??'';
  $('mat').value=sp?.material??'';
  fillStock(sp,true);
}
function applyPreset(key) {
  const sp=presets.find(row=>row.id===key);
  if (!sp) return;
  setDimensions(sp);
  singleMin=null;
  $('matchStatus').textContent='已套用'+sp.name+'示例。材质、出血请与制作方确认，安装余量另计。';
  invalidate();
}
$('preset').onchange=e=>applyPreset(e.target.value);
function matchSpec(){
  $('preset').value='';
  const key=$('itemId').value.trim().toLowerCase();
  const sp=(userSheet || [...library,...sampleSpecs]).find(row=>String(row.id).toLowerCase()===key);
  setDimensions(sp);
  if(sp) $('itemId').value=sp.id;
  if(!userSheet)singleMin=null;
  $('matchStatus').textContent=sp?(userSheet?'已匹配导入表 · ':'已匹配示例表 · ')+(sp.name||sp.id)+'，请核对单位和材质。':
    (userSheet?'当前尺寸表没有对应编号。':'未匹配示例编号。')+'请导入尺寸表或手动填写。';
}
$('importSpec').onclick=()=>$('singleSheet').click();
$('singleSheet').onchange=async e=>{
  const file=e.target.files[0];
  if (!file) return;
  e.target.value='';
  $('controls').disabled=true;
  userSheet=null;
  result=null;
  setDimensions(null);
  refresh();
  showMessage('正在读取尺寸表…');
  try{
    userSheet=normalizeSheet(await readSheet(file));
    sheetFiles.set(userSheet,file);
    $('matchStatus').textContent='已导入 '+file.name+'，请选择对应的设计稿。';
    showMessage();
  }catch(err){
    $('matchStatus').textContent='表格未导入，请重新选择。';
    showMessage(err.message,true);
  }finally{$('controls').disabled=false}
  if(userSheet)autoSingle();
};
$('one').oninput = e => {
  if(['file','singleSheet','preset'].includes(e.target.id)) return;
  if(e.target.id==='mat')fillStock({material:$('mat').value},false);
  if(e.target.id==='singleAI'){invalidate();return}
  if(e.target.id!=='itemId') $('preset').value='';
  $('matchStatus').textContent='手动填写，请按尺寸表核对宽高、材质和出血。';
  invalidate();
};
$('drop').onclick = () => $('file').click();
$('file').onchange = e => {choose(e.target.files[0]);e.target.value='';};
$('drop').ondragover = e => {e.preventDefault();$('drop').classList.add('over');};
$('drop').ondragleave = () => $('drop').classList.remove('over');
$('drop').ondrop = e => {
  e.preventDefault();
  $('drop').classList.remove('over');
  if ($('controls').disabled) return;
  if (e.dataTransfer.files.length>1 || Array.from(e.dataTransfer.items||[]).some(i=>i.webkitGetAsEntry?.()?.isDirectory)){
    if($('batchControls').disabled)return showMessage('请等待当前批次完成。',true);
    setMode(true);
    return importDrop(e.dataTransfer);
  }
  if(e.dataTransfer.files.length===1 && validSheet(e.dataTransfer.files[0])){
    $('singleSheet').files=e.dataTransfer.files;
    return $('singleSheet').onchange({target:$('singleSheet')});
  }
  choose(e.dataTransfer.files[0]);
};
$('resetForm').onclick = () => {
  userSheet=null;
  singleMin=null;
  $('one').reset();
  fillStock(null,true);
  $('matchStatus').textContent='导入尺寸表后自动出稿。也可选择常用尺寸，手动生成。';
  setSource(null,'');
};
$('demo').onclick = () => {
  userSheet=null;
  const guide=presets.find(row=>row.id==='BOM-A6');
  $('itemId').value=guide.id;
  $('preset').value=guide.id;
  setDimensions(guide);
  $('matchStatus').textContent='主舞台导视牌示例。请与制作方核对材质和出血。';
  setSource({name:'BOM-A6.png'},demoUrl);
};
$('swap').onclick = () => {
  $('preset').value='';
  [$('wMm').value,$('hMm').value]=[$('hMm').value,$('wMm').value];
  $('matchStatus').textContent='已互换成品宽高，请核对物料方向。';
  invalidate();
};

$('one').onsubmit = async event => {
  event.preventDefault();
  if (!source) return $('file').click();
  if (localFile) return showMessage('双击「启动.bat」后，请在自动打开的页面中选择设计稿。',true);
  if (result) return;
  if ($('make').disabled) return showMessage('请先核对原稿与成品的宽高比。',true);
  const fields=spec();
  if(!fields.material)return showMessage('请填写材质或纸张类型。',true);
  const original=(userSheet||library).find(row=>row.id===fields.id);
  await generateSingle({...original,...fields,min_ppi:singleMin});
};
async function generateSingle(sp){
  if($('controls').disabled)return;
  $('controls').disabled=true;
  $('aiStart').disabled=true;
  $('make').hidden=true;
  showMessage('本机 AI 正在分析四边、处理出血并检查裁切风险…');
  try {
    const file = sourceUrl===demoUrl ? await (await fetch(demoUrl)).blob() : source;
    result=verifiedOutput(await api('one',{...sp,enhance:$('singleAI').checked,image:await asData(file)}),sp);
    $('pdf').href=$('open').href=output(result.pdf);
    $('png').href=output(result.png);
    showProof($('singleProof'),result.pdf,result.id);
    showMessage('本机 AI 已分析四边。'+result.edge_ai.note+'。PDF 已渲染，8 条裁切线通过本机 AI 复核。'+(result.factor>1?'本机 AI '+result.factor+' 倍，'+result.original_ppi+' → '+result.ppi+' PPI，请校样并核对小字和二维码。':'原稿 '+result.ppi+' PPI，未放大。')+' '+result.basis+'。');
    refresh();
  } catch (e) {showMessage(e.message,true);}
  finally {
    $('controls').disabled=false;
    $('aiStart').disabled=$('batchControls').disabled;
    $('make').hidden=!!result;
  }
};
refresh();

function link(title,url,download=false) {
  const a=document.createElement('a');
  a.textContent=title;
  a.href=url;
  if (download) a.download='';
  else a.target='_blank';
  return a;
}
function samplePath(sp){
  return [sp.id,sp.name,sp.material,sp.w_mm+'x'+sp.h_mm+'mm','每边出血'+sp.bleed_mm+'mm','印刷稿'].join('_');
}
function displayLibrary(items,cache='') {
  $('rows').replaceChildren();
  $('count').textContent = items.length+' 个物料 · 原稿 · PDF · PNG';
  for (const sp of items) {
    const row=$('rows').insertRow();
    for (const value of [sp.name, sp.id, sp.w_mm+' × '+sp.h_mm+' mm',sp.bleed_mm+' mm',sp.material]) {
      row.insertCell().textContent=value;
    }
    const zoom=proofButton(()=> {
      $('sampleZoom').showModal();
      showProof($('libraryProof'),samplePath(sp)+'.pdf',sp.id);
    });
    zoom.dataset.item=sp.id;
    row.insertCell().append(zoom,link('原稿','designs/'+encodeURIComponent(sp.id)+'.png'),
      link('PDF',output(samplePath(sp)+'.pdf')+cache),link('PNG',output(samplePath(sp)+'.png')+cache));
  }
}
let completed=[],aiBatchSheet=null,batchTasks=[],batchVersion=0;
let sampleMode=false;
function progress(msg,error=false,state='') {
  $('progress').classList.toggle('busy',state==='busy');
  $('progress').classList.toggle('done',state==='done');
  $('progress').textContent=msg;
  $('progress').classList.toggle('error',error);
}
function clearBatch() {
  ++batchVersion;
  clearProof($('batchProof'));
  completed=[];
  batchTasks=[];
  sampleMode=false;
  $('batchList').replaceChildren();
  $('manifest').hidden=$('zip').hidden=true;
  $('run').hidden=$('singleActions').hidden=$('matchNote').hidden=true;
  $('matchNote').replaceChildren();
  $('autoDownload').removeAttribute('href');
  $('autoOpen').removeAttribute('href');
  $('batchTitle').textContent='物料清单';
  progress('同一批次内，相同编号和参数只出一份。全部完成后可打包下载 PDF 和印刷交接清单。');
}
// 文件选择器只负责收集文件。当前批次独立保存，便于分次补选和移除冲突项。
let batchArt=[],batchSheets=[],wholeOrder=false;
const relativeNames=new WeakMap();
const displayPath=f=>relativeNames.get(f)||f.webkitRelativePath||f.name;
const sheetColumns={name:'名称',w_mm:'成品宽',h_mm:'成品高',material:'材质',paper_type:'纸张类型',gsm:'克重',thickness_mm:'厚度',bleed_mm:'每边出血',min_ppi:'最低 PPI',qty:'印数',note:'制作备注'};
function attribute(row,key){
  let s=String(row[key]??'').trim();
  if(key==='thickness_mm')s=(s||row.material?.match(/([\d.]+)\s*(?:mm|毫米)/i)?.[1]||'').replace(/\s*(mm|毫米)$/i,'');
  if(key==='gsm')s=(s||row.material?.match(/([\d.]+)\s*(?:gsm|g|克)/i)?.[1]||'').replace(/\s*(g\/m[2²]|gsm|g|克)$/i,'');
  if(key==='bleed_mm'&&['','auto','自动'].includes(s.toLowerCase()))return '自动';
  if(['w_mm','h_mm','bleed_mm','min_ppi','gsm','thickness_mm'].includes(key)&&s&&Number.isFinite(Number(s)))return String(Number(s));
  return s;
}
async function mergeSheets(sheets,stats,version){
  const rows=new Map();
  for(const sheet of sheets){
    let parsed;
    try{
      const table=await readSheet(sheet);
      if(version!==batchVersion)return [];
      if(Array.isArray(table)&&!table.length){stats.blank++;continue}
      parsed=normalizeSheet(table);
    }catch(err){throw Error(displayPath(sheet)+' — '+err.message)}
    for(const row of parsed){
      const id=row.id.toLowerCase(),prev=rows.get(id);
      if(!prev){rows.set(id,{row,sheet});continue}
      const diff=Object.keys(sheetColumns).filter(k=>attribute(prev.row,k)!==attribute(row,k));
      if(diff.length){
        const describe=diff.map(k=>sheetColumns[k]+'（'+(attribute(prev.row,k)||'空')+' / '+(attribute(row,k)||'空')+'）').join('、');
        throw Error(row.id+' 制作参数冲突，'+displayPath(prev.sheet)+' 与 '+displayPath(sheet)+' 的'+describe+'不同。请在「查看文件」中移除错误的表，或修正后重新导入。');
      }
      stats.rows++;
    }
  }
  if(!rows.size)throw Error('所选尺寸表都没有物料，填写后再导入。');
  return Array.from(rows.values(),x=>x.row);
}
async function sameArtwork(a,b){
  if(a===b)return true;
  if(a.size!==b.size)return false;
  // 分块比对原始字节，名称相同但画面不同必须由用户决定。
  for(let start=0;start<a.size;start+=1048576){
    const [x,y]=await Promise.all([a,b].map(async file=>new Uint8Array(await file.slice(start,start+1048576).arrayBuffer())));
    if(x.length!==y.length||x.some((value,i)=>value!==y[i]))return false;
  }
  return true;
}
function updateUploads(stats=null){
  const n=batchArt.length,m=batchSheets.length;
  $('artLabel').textContent=n===1?batchArt[0].name:n?'已选 '+n+' 张设计稿':'批量选择设计稿';
  $('sheetLabel').textContent=m>1?'已选 '+m+' 份尺寸表':batchSheets[0]?.name || (aiBatchSheet?'已确认的尺寸表':'批量选择尺寸表');
  $('selectionBar').hidden=!(n||m||aiBatchSheet);
  const parts=[n+' 张设计稿',aiBatchSheet?'已确认的尺寸表':m+' 份尺寸表'];
  if(stats){
    parts.push('合并为 '+stats.items+' 项物料');
    if(stats.rows)parts.push('合并 '+stats.rows+' 行重复数据');
    if(stats.images)parts.push('去重 '+stats.images+' 张相同稿件');
    if(stats.blank)parts.push('跳过 '+stats.blank+' 份空表');
  }
  $('selectionSummary').textContent=parts.join('  ·  ');
  if(!$('fileDetails').hidden)showFiles(true);
}
function showFiles(open){
  $('manageFiles').textContent=open?'收起文件':'查看文件';
  $('manageFiles').setAttribute('aria-expanded',String(open));
  const host=$('fileDetails');
  host.hidden=!open;
  host.replaceChildren();
  if(!open)return;
  for(const group of [batchSheets,batchArt])group.forEach((file,i)=>{
    const line=document.createElement('div'),name=document.createElement('span'),remove=document.createElement('button');
    line.className='row';
    name.textContent=displayPath(file);
    remove.type='button';remove.className='link';remove.textContent='移除';
    remove.setAttribute('aria-label','移除 '+name.textContent);
    remove.onclick=()=>{
      if($('batchControls').disabled)return;
      group.splice(i,1);
      if(!batchArt.length&&!batchSheets.length&&!aiBatchSheet)return resetBatch();
      prepareBatch();
    };
    line.append(name,remove);
    host.append(line);
  });
}
$('manageFiles').onclick=()=>showFiles($('fileDetails').hidden);
function setResult(task,msg,state){
  task.status.className=state||'';
  task.status.textContent=msg;
}
function addRow(task){
  const {sp,file,sample}=task;
  const row=$('batchList').insertRow();
  const cell=(value,detail)=>{
    const td=row.insertCell();
    td.textContent=value;
    if(detail){const sub=document.createElement('small');sub.textContent=detail;td.append(sub)}
    return td;
  };
  const first=cell('');first.className='artCell';
  if(sample || file){
    const img=document.createElement('img');
    img.alt='';
    if(sample)img.src='thumbs/'+encodeURIComponent(sp.id)+'.png';
    else if(!/\.tiff?$/i.test(file.name)){
      const url=URL.createObjectURL(file);
      img.onload=img.onerror=()=>{URL.revokeObjectURL(url);if(!img.naturalWidth)img.hidden=true};
      img.src=url;
      img.loading='lazy';
    }
    first.append(img);
  }
  first.append(document.createTextNode(sp.id));
  if(sp.name){const sub=document.createElement('small');sub.textContent=sp.name;first.append(sub)}
  const w=Number(sp.w_mm),h=Number(sp.h_mm),b=Number(sp.bleed_mm);
  const valid=[sp.w_mm,sp.h_mm,sp.bleed_mm].every(n=>n!=null && String(n).trim() && Number.isFinite(Number(n)));
  const size=(x,y)=>+x.toFixed(4)+' × '+ +y.toFixed(4);
  task.sizeCell=cell(Number.isFinite(w+h)?size(w,h):'缺尺寸',valid?'含出血 '+size(w+2*b,h+2*b):'');
  task.bleedCell=cell(valid?b+' mm':'待估算');
  task.stockCell=cell(sp.material||'缺材质',sp.qty?sp.qty+' 份':'');
  task.ppi=cell('—');
  task.status=cell(file||sample?'待检查':'缺少设计稿');
  task.action=cell('待预检');
}
async function imageData(task){
  if(!task.sample) return asData(task.file);
  const response=await fetch('designs/'+encodeURIComponent(task.sp.id)+'.png',{cache:'no-store'});
  if(!response.ok) throw Error('找不到示例设计稿');
  return asData(await response.blob());
}
async function prepareBatch(samples=false){
  if($('batchControls').disabled)return;
  clearBatch();
  const version=batchVersion;
  sampleMode=samples;
  const sheets=batchSheets,files=batchArt;
  const stats={rows:0,images:0,blank:0,items:0};
  const singleChoice=files.length===1&&!wholeOrder;
  updateUploads();
  if(samples){
    $('artLabel').textContent='江岸设计周 · 10 张示例';
    $('sheetLabel').textContent='示例尺寸表';
  }
  try{
    if(!samples&&!sheets.length&&!aiBatchSheet)return progress(files.length?'已选 '+files.length+' 张设计稿，请批量选择对应的尺寸表。':'请选择设计稿和尺寸表。');
    progress('正在读取尺寸表…',false,'busy');
    let list=samples?normalizeSheet(library):aiBatchSheet?normalizeSheet(aiBatchSheet):await mergeSheets(sheets,stats,version);
    if(version!==batchVersion)return;
    stats.items=list.length;
    if(!samples)updateUploads(stats);
    const images=new Map();
    let scope='';
    if(!samples && files.length){
      for(const file of files)if(!validFile(file))throw Error(file.name+' 格式不支持。');
      const matches=files.map(file=>forImage(list,file,singleChoice));
      const missing=matches.indexOf(null);
      if(missing>=0)throw Error(noMatch(files[missing]));
      if(singleChoice){
        scope=list.length===1?'按尺寸表唯一一行出稿':'已自动匹配 '+matches[0].id+' · '+(matches[0].name||files[0].name);
        list=matches;
      }
      for(const [i,sp] of matches.entries()){
        const key=sp.id.toLowerCase(),file=files[i],prev=images.get(key);
        if(prev){
          const equal=await sameArtwork(prev,file);
          if(version!==batchVersion)return;
          if(!equal)throw Error(sp.id+' 对应不同的设计稿，'+displayPath(prev)+' 和 '+displayPath(file)+'。请在「查看文件」中移除不使用的稿件。');
          stats.images++;
        }else images.set(key,file);
      }
      updateUploads(stats);
    }
    if(!samples && files.length && !singleChoice && $('subset').checked){
      const count=list.length;
      list=list.filter(row=>images.has(row.id.toLowerCase()));
      scope='仅出已选物料 · '+list.length+' / '+count+' 项';
    }
    batchTasks=list.map(row=>({sp:{...row,enhance:$('autoAI').checked,increase_bleed:$('raiseBleed').checked},file:images.get(row.id.toLowerCase()),sample:samples}));
    $('manifest').hidden=false;
    $('batchTitle').textContent=scope || (samples?'江岸设计周 · 示例物料':'本批物料')+'  /  '+list.length+' 项';
    batchTasks.forEach(addRow);
    if(!samples&&!files.length)return progress('已读取 '+list.length+' 项，请多选设计稿，或点击「批量导入整个文件夹」选择包含图片的目录。');
    let failed=0;
    for(const [i,task] of batchTasks.entries()){
      if(version!==batchVersion)return;
      const {sp,file}=task;
      progress('正在检查 '+(i+1)+' / '+list.length+' · '+sp.id,false,'busy');
      try{
        if(!samples&&!file)throw Error('缺少设计稿');
        requireSpec(sp);
        const image=await imageData(task);
        if(version!==batchVersion)return;
        const info=await api('check',{...sp,image});
        if(version!==batchVersion)return;
        task.plan=info;
        function detail(cell,main,note,alert=false){
          cell.textContent=main;
          const sub=document.createElement('small');
          sub.textContent=note;
          if(alert)sub.className='alert';
          cell.append(sub);
        }
        const b=info.bleed_mm;
        const media=[info.paper_type&&info.paper_type!==info.material?info.paper_type:'',
          info.gsm?info.gsm+' g/m²':info.paper_job?'克重待确认':'',
          info.thickness_mm?'厚 '+info.thickness_mm+' mm':'厚度待确认',sp.qty?sp.qty+' 份':''];
        detail(task.stockCell,info.material,media.filter(Boolean).join(' · '));
        const size=(w,h)=>+w.toFixed(4)+' × '+ +h.toFixed(4);
        detail(task.sizeCell,size(info.w_mm,info.h_mm),'含出血 '+size(info.w_mm+2*b,info.h_mm+2*b));
        detail(task.bleedCell,b+' mm','裁切线 '+info.mark+' mm');
        if(info.basis!=='按指定值'||b<info.suggested){
          const flag=document.createElement('small');
          flag.className='alert';
          flag.textContent=b<info.suggested?'按表，建议核对 '+info.suggested+' mm':info.basis;
          task.bleedCell.append(flag);
        }
        task.action.textContent=info.filename;
        detail(task.ppi,info.factor>1?info.original_ppi+' → '+info.ppi:info.ppi+' PPI',
          (info.factor>1?'AI '+info.factor+' 倍 · ':'')+(info.provided?'要求 ':'建议 ')+info.target,info.factor>1);
        task.ppi.title=info.width+' × '+info.height+' px';
        setResult(task,'已匹配','pass');
      }catch(err){
        setResult(task,err.message,'error');
        failed++;
      }
    }
    if(version!==batchVersion)return;
    if(failed)throw Error(failed+' 项需要修正，尚未生成文件。请查看下方清单，可追加缺少的文件或重新选择。');
    await generateBatch();
  }catch(e){if(version===batchVersion)progress(e.message,true)}
}
function acceptFiles(selection,{folder=false,append=false}={}){
  if($('batchControls').disabled)return;
  const files=Array.from(selection).filter(f=>!f.name.startsWith('~$'));
  const sheets=files.filter(validSheet),arts=files.filter(validFile);
  if(!sheets.length&&!arts.length||(!folder && sheets.length+arts.length!==files.length)){
    return progress('请选择含设计稿或尺寸表的文件夹，或多选 PNG、JPG、BMP、TIFF、XLSX、CSV、JSON 文件。',true);
  }
  const fullImport=folder&&sheets.length&&arts.length;
  if(!append && (fullImport||sampleMode))resetBatch();
  if(arts.length)batchArt=append?[...batchArt,...arts]:arts;
  if(sheets.length){
    aiBatchSheet=null;
    $('aiBatchInfo').hidden=true;
    batchSheets=append?[...batchSheets,...sheets]:sheets;
  }
  if(arts.length)wholeOrder=!!(folder||append||arts.length>1);
  return prepareBatch();
}
for(const id of ['many','sheet','folderInput','moreFiles','moreFolder']){
  $(id).onchange=e=>{
    const files=Array.from(e.target.files);
    e.target.value='';
    if(files.length)acceptFiles(files,{folder:id==='folderInput'||id==='moreFolder',append:id.startsWith('more')});
  };
}
function resetBatch(){
  batchArt=[];batchSheets=[];wholeOrder=false;
  aiBatchSheet=null;
  $('aiBatchInfo').hidden=true;
  showFiles(false);
  clearBatch();
  updateUploads();
}
$('resetBatch').onclick=()=>{
  resetBatch();
  $('subset').checked=$('raiseBleed').checked=false;
  $('autoAI').checked=true;
};
for(const id of ['subset','autoAI','raiseBleed'])$(id).onchange=()=>{
  if(sampleMode||batchArt.length||batchSheets.length||aiBatchSheet)prepareBatch(sampleMode);
};
$('pickFolder').onclick=()=>$('folderInput').click();
$('addFiles').onclick=()=>$('moreFiles').click();
$('addFolder').onclick=()=>$('moreFolder').click();

async function collectEntry(entry,files){
  if(entry.isFile){
    const file=await new Promise((resolve,reject)=>entry.file(resolve,reject));
    relativeNames.set(file,entry.fullPath.replace(/^\//,''));
    files.push(file);
  }else if(entry.isDirectory){
    const reader=entry.createReader();
    for(;;){
      const children=await new Promise((resolve,reject)=>reader.readEntries(resolve,reject));
      if(!children.length)break;
      for(const child of children)await collectEntry(child,files);
    }
  }
}
async function importDrop(transfer){
  if($('batchControls').disabled)return;
  // 拖放权限只在 drop 事件内生效，遍历前先取得全部入口。
  const items=Array.from(transfer.items||[]).filter(i=>i.kind==='file');
  const entries=items.map(i=>i.webkitGetAsEntry?.());
  const fallback=Array.from(transfer.files);
  if(!entries.some(e=>e?.isDirectory))return acceptFiles(fallback);
  clearBatch();
  const version=batchVersion;
  progress('正在读取文件夹和子文件夹…',false,'busy');
  try{
    const files=[];
    for(const [i,entry] of entries.entries()){
      if(entry)await collectEntry(entry,files);
      else if(fallback[i])files.push(fallback[i]);
      else throw Error('无法读取文件');
      if(version!==batchVersion)return;
    }
    return acceptFiles(files,{folder:true});
  }catch(err){
    if(version===batchVersion)progress('未能读取整个目录，请点击「批量导入整个文件夹」重新选择。',true);
  }
}
$('examples').onclick=()=>{resetBatch();prepareBatch(true)};
$('tryAI').onclick=async()=>{
  resetBatch();
  $('autoAI').checked=true;
  const version=batchVersion;
  progress('正在读取四张本地测试图…',false,'busy');
  try{
    const files=await Promise.all(['AI-1.png','AI-2.png','AI-3.png','AI-4.png','测试.csv'].map(async name=>{
      const reply=await fetch('AI放大试用/'+name);
      if(!reply.ok)throw Error('缺少 AI 放大试用文件，请完整解压。');
      const blob=await reply.blob();
      return new File([blob],name,{type:blob.type});
    }));
    if(version===batchVersion)acceptFiles(files);
  }catch(e){if(version===batchVersion)progress(e.message,true)}
};
$('pickArt').onclick=()=>$('many').click();
$('pickSheet').onclick=()=>$('sheet').click();
$('batchControls').ondragover=e=>{e.preventDefault();$('batchControls').classList.add('over')};
$('batchControls').ondragleave=e=>{if(!$('batchControls').contains(e.relatedTarget))$('batchControls').classList.remove('over')};
$('batchControls').ondrop=e=>{
  e.preventDefault();
  $('batchControls').classList.remove('over');
  importDrop(e.dataTransfer);
};
$('run').onclick=()=>generateBatch();
async function generateBatch(){
  if(!batchTasks.length||$('batchControls').disabled)return;
  $('batchControls').disabled=$('aiStart').disabled=true;
  $('run').hidden=true;
  const total=batchTasks.length;
  try{
    for(const [i,task] of batchTasks.entries()){
      const {sp}=task;
      if(task.pdf)continue;
      progress('本机 AI 分析四边与裁切风险 · '+(task.plan.factor>1?'本机 AI 放大 '+task.plan.factor+' 倍，正在生成并核对 ':'正在生成并核对 ')+''+(i+1)+' / '+total+' · '+sp.id,false,'busy');
      setResult(task,'生成中…');
      task.action.textContent=task.plan.filename;
      try{
        const data=await api('one',{...sp,image:await imageData(task)});
        verifiedOutput(data,sp);
        task.pdf=data.pdf;
        setResult(task,data.factor>1?'待校样':'已核验',data.factor>1?'reviewMark':'pass');
        task.edge=data.edge_ai;
        const aiLine=document.createElement('small');
        aiLine.textContent=task.edge.review.length?'复核'+task.edge.review.join('、')+'侧':'AI 已查四边';
        aiLine.textContent+=' · 裁切线 8/8';
        aiLine.title=task.edge.note+'。'+task.edge.marks.model+' 已检查 8 条线';
        if(task.edge.review.length)aiLine.className='edgeAlert';
        task.status.append(aiLine);
        const method=document.createElement('small');
        method.textContent=task.edge.summary;
        task.bleedCell.append(method);
        const detail=proofButton(()=>{
          showProof($('batchProof'),task.pdf,sp.id);
          $('batchProof').scrollIntoView({block:'center'});
        });
        task.action.replaceChildren(link(data.filename,output(data.pdf)),document.createElement('br'),detail,link('下载',output(data.pdf),true));
        task.action.title=data.filename;
      }catch(e){setResult(task,e.message,'error')}
    }
    completed=batchTasks.map(task=>task.pdf).filter(Boolean);
    const ok=completed.length===total;
    const first=batchTasks.find(task=>task.pdf);
    if(first && $('batchProof').hidden)showProof($('batchProof'),first.pdf,first.sp.id);
    $('zip').hidden=!ok||total===1;
    $('run').hidden=ok;
    if(ok&&total===1){
      $('autoOpen').href=$('autoDownload').href=output(completed[0]);
      $('singleActions').hidden=false;
    }
    $('zip').textContent='批量下载 ZIP · '+total+' 份 PDF 和交接清单';
    const noLimit=batchTasks.some(t=>!String(t.sp.min_ppi??'').trim());
    const flagged=batchTasks.filter(t=>t.edge?.review.length);
    const enhanced=batchTasks.filter(t=>t.plan.factor>1).length;
    const estimated=batchTasks.some(t=>t.plan.basis!=='按指定值');
    $('progress').classList.toggle('review',!!enhanced||estimated||!!flagged.length);
    const edgeNote=flagged.length?' '+flagged.length+' 份有贴边细节，见清单中的复核提示。':'';
    const note=edgeNote+(enhanced?' '+enhanced+' 份 AI 增强稿待校样，请核对小字、标志和二维码。':'')+(estimated?' 请与印厂确认估算或加大的出血。':'')+(noLimit?' 缺少目标 PPI 的项目已按幅面估算。':'');
    progress(ok?(total===1?'已生成 '+batchTasks[0].plan.filename:'已生成 '+total+' / '+total+' 份 PDF')+'，每份均已完成本机 AI 四边分析，PDF 渲染后逐条检查了 8 条裁切线。'+note:
      '已生成 '+completed.length+' / '+total+' 份 PDF，请查看失败原因。',!ok,ok?'done':'');
  }finally{
    $('batchControls').disabled=false;
    $('aiStart').disabled=$('controls').disabled;
  }
}
$('zip').onclick=async()=>{
  $('zip').disabled=true;
  const version=batchVersion;
  try{
    const {zip}=await api('package',{paths:completed});
    if(version!==batchVersion)return;
    const a=link('PDF',output(zip),true);
    a.download=(sampleMode?'江岸设计周':'印刷文件')+'-'+completed.length+'份PDF.zip';
    a.click();
  }catch(e){progress(e.message,true)}
  finally{$('zip').disabled=false}
};
clearBatch();

let library=[{"id": "BOM-A1", "name": "主舞台背景墙", "w_mm": 4000, "h_mm": 2000, "bleed_mm": 20, "material": "哑光喷绘布", "min_ppi": 75}, {"id": "BOM-A2", "name": "入口门头横板", "w_mm": 4000, "h_mm": 800, "bleed_mm": 20, "material": "喷绘布", "min_ppi": 75}, {"id": "BOM-A3", "name": "入口左立柱", "w_mm": 600, "h_mm": 2400, "bleed_mm": 10, "material": "哑膜背胶", "min_ppi": 100}, {"id": "BOM-A4", "name": "入口右立柱", "w_mm": 600, "h_mm": 2400, "bleed_mm": 10, "material": "哑膜背胶", "min_ppi": 100}, {"id": "BOM-A5", "name": "签到台正面围挡", "w_mm": 1800, "h_mm": 750, "bleed_mm": 10, "material": "哑膜背胶", "min_ppi": 120}, {"id": "BOM-A6", "name": "主舞台导视牌", "w_mm": 600, "h_mm": 900, "bleed_mm": 5, "material": "5mm雪弗板", "min_ppi": 150}, {"id": "BOM-A7", "name": "签到区地贴", "w_mm": 800, "h_mm": 300, "bleed_mm": 5, "material": "防滑地贴", "min_ppi": 150}, {"id": "BOM-A8", "name": "会场平面导览图", "w_mm": 900, "h_mm": 1350, "bleed_mm": 10, "material": "5mm雪弗板", "min_ppi": 150}, {"id": "BOM-A9", "name": "城市设计展墙画面", "w_mm": 2400, "h_mm": 1600, "bleed_mm": 10, "material": "哑光写真背胶", "min_ppi": 100}, {"id": "BOM-A10", "name": "分论坛厅门牌", "w_mm": 420, "h_mm": 210, "bleed_mm": 3, "material": "5mm雪弗板", "min_ppi": 300}];
const presets=[library[5],...[{"id": "RB", "name": "易拉宝", "w_mm": 800, "h_mm": 2000, "bleed_mm": 5, "material": "哑光PP合成纸"}, {"id": "A2", "name": "A2 海报", "w_mm": 420, "h_mm": 594, "bleed_mm": 3, "material": "157g铜版纸"}, {"id": "A3", "name": "A3 海报", "w_mm": 297, "h_mm": 420, "bleed_mm": 3, "material": "157g铜版纸"}, {"id": "A4", "name": "A4 海报", "w_mm": 210, "h_mm": 297, "bleed_mm": 3, "material": "157g铜版纸"}, {"id": "CARD", "name": "签到台卡", "w_mm": 148, "h_mm": 105, "bleed_mm": 3, "material": "300g白卡"}],...library.filter(s=>s.id!=="BOM-A6")];
for(const sp of presets) $('preset').add(new Option(sp.name+' · '+sp.w_mm+' × '+sp.h_mm+' mm',sp.id));
displayLibrary(library);
if (!localFile) fetch('尺寸表.json',{cache:'no-store'}).then(r=>r.json()).then(items=>{
  library=items;
  displayLibrary(library);
}).catch(()=>{
  $('examples').disabled=true;
  $('count').textContent='尺寸表读取失败，以下为内置示例';
});


function openSampleDetail(){
  if(!location.hash.startsWith('#proof/') || $('sampleZoom').open)return;
  const id=location.hash.slice(7);
  const button=[...$('rows').querySelectorAll('.proofBtn')].find(b=>b.dataset.item===id);
  if(button){
    button.click();
    history.replaceState(null,'',location.pathname+location.search);
  }
}
window.addEventListener('hashchange',openSampleDetail);
openSampleDetail();

// SAIG:collaboration:start
;((n,roles,label)=>{
 function mount(){
   if(document.querySelector('saig-collaboration'))return
   const node=document.createElement('saig-collaboration')
   const root=node.attachShadow({mode:'open'})
   root.innerHTML='<style>:host{display:block;position:relative;background:#e6f2ec;color:#194d43;font:13px/1.5 "Microsoft YaHei",sans-serif;letter-spacing:0;text-align:left}div{display:flex;align-items:center;gap:12px;max-width:1150px;margin:auto;padding:3px 14px;flex-wrap:wrap}span{flex:1}a,summary{color:#11594c;font-weight:600;padding:5px 0;cursor:pointer;text-decoration:none}a:hover{text-decoration:underline}details{max-width:1150px;margin:auto}details>div{padding:8px 0 12px}summary{white-space:nowrap}input{max-width:130px;font:inherit;padding:7px;border:1px solid #7faaa0;border-radius:6px}small{font-size:12px}dialog{max-width:min(360px,82vw);border:none;border-radius:16px;padding:24px;color:#174038}dialog::backdrop{background:#132b2990}dialog p{line-height:1.75}dialog a,button{display:inline-block;background:#11634e;color:white;border:0;border-radius:9px;padding:10px 14px;font:inherit;cursor:pointer}button{background:#edf3ef;color:#154638;margin-left:10px}h3{font-size:18px;margin:0} @media(max-width:600px){span{display:none}div{justify-content:space-between;padding:4px 12px;gap:6px}}@media print{:host{display:none!important}}</style>'+
   '<div><span>#'+n+'　'+roles+'</span><a href="#" id="new">发起协作</a><a id="open" target="_blank" rel="noopener noreferrer">账号与消息 ↗</a></div>'+
   '<dialog><h3>'+roles+'</h3><p>关联本项目的虚拟编号，进入后核对内容、选择接收人。不会自动发送页面资料。</p><label>'+label+'　<input maxlength="36" placeholder="选填，如 A-02"></label><p><small>仅用虚拟编号，不填姓名、电话或口令。请先在主机运行「启动全题协作.cmd」。</small></p><a id="go" target="_blank" rel="noopener noreferrer">进入协作</a><button type="button">取消</button></dialog>'
   const find=s=>root.querySelector(s),popup=find('dialog'),input=find('input')
   const host=/^(10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.)/.test(location.hostname)&&/^[\d.]+$/.test(location.hostname)?location.hostname:'127.0.0.1'
   const url='http://'+host+':8611/#space-'+n
   find('#open').href=url
   find('#new').onclick=e=>{e.preventDefault();popup.showModal();input.focus()}
   find('button').onclick=()=>popup.close()
   find('#go').href=url
   input.oninput=()=>{input.setCustomValidity('');find('#go').href=url+(input.value.trim()?'/'+encodeURIComponent(input.value.trim()):'')}
   find('#go').onclick=e=>{
     if(!/^[\p{Script=Han}\w-]{0,36}$/u.test(input.value.trim())||/\d{7}/.test(input.value)){
       e.preventDefault();input.setCustomValidity('请用汉字、字母、短数字、下划线或连字符');input.reportValidity()
     }else popup.close()
   }
   document.body.prepend(node)
 }
 if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',mount)
 else mount()
})(29,"设计师 × 印前审核","印刷批次")
// SAIG:collaboration:end

'use strict';
// 只读取本工作台生成的单页 PDF。PDF.js 在本机渲染，辅助范围始终与画面分层。
function proofButton(action){
  const button=document.createElement('button');
  button.type='button';
  button.className='link proofBtn';
  button.textContent='放大核对';
  button.onclick=action;
  return button;
}
const pendingProofs=new WeakMap();
function clearProof(host){
  pendingProofs.get(host)?.abort();
  pendingProofs.delete(host);
  host.replaceChildren();
  host.hidden=true;
}
document.getElementById('sampleZoom').onclose=()=>clearProof(document.getElementById('libraryProof'));

function proofBoxes(bytes){
  // engine._save_pdf 把页面字典写在第一个图像流之前，框坐标单位是 pt。
  const header=new TextDecoder('latin1').decode(bytes.subarray(0,8192)).split('stream')[0];
  const read=name=>{
    const match=header.match(new RegExp('/'+name+'\\s*\\[([^\\]]+)\\]'));
    const box=match?.[1].trim().split(/\s+/).map(Number);
    if(box?.length!==4 || !box.every(Number.isFinite))throw Error('PDF 尺寸框无法读取');
    return box;
  };
  const trim=read('TrimBox'),bleed=read('BleedBox'),media=read('MediaBox');
  const [x,y,r,t]=trim;
  const margins=[x-bleed[0],y-bleed[1],bleed[2]-r,bleed[3]-t];
  if(x>=r||y>=t||margins.some(m=>m<-.001||Math.abs(m-margins[0])>.01))throw Error('四边出血值不一致');
  return {trim,bleed,media,margin:Math.max(0,margins[0])};
}

async function proofCrop(page,x,y,w,h,scale,signal){
  signal.throwIfAborted();
  const canvas=document.createElement('canvas');
  canvas.width=Math.ceil(w*scale-1e-7);
  canvas.height=Math.ceil(h*scale-1e-7);
  const ctx=canvas.getContext('2d',{willReadFrequently:true});
  const render=page.render({canvasContext:ctx,viewport:page.getViewport({scale}),
    transform:[1,0,0,1,-x*scale,-y*scale],background:'white'});
  const cancel=()=>render.cancel();
  signal.addEventListener('abort',cancel,{once:true});
  try{await render.promise}finally{signal.removeEventListener('abort',cancel)}
  return canvas;
}

function cropLabel(canvas){
  const {width:w,height:h}=canvas,ctx=canvas.getContext('2d');
  const pixels=ctx.getImageData(0,0,w,h).data;
  let x0=w,x1=-1,y0=h,y1=-1;
  for(let y=0;y<h;y++)for(let x=0;x<w;x++){
    if(pixels[(y*w+x)*4]>215)continue;
    x0=Math.min(x0,x);x1=Math.max(x1,x);y0=Math.min(y0,y);y1=Math.max(y1,y);
  }
  if(x1<0)throw Error('未读取到标签');
  const label=document.createElement('canvas');
  label.width=x1-x0+13;label.height=y1-y0+13;
  label.getContext('2d').drawImage(canvas,6-x0,6-y0);
  label.setAttribute('role','img');
  label.setAttribute('aria-label','PDF 底部的物料编号、材质、尺寸、每边出血、有效分辨率与裁切线数量');
  return label;
}

async function renderProof(path,signal){
  const pdfjs=await import('./vendor/pdfjs/pdf.min.js');
  pdfjs.GlobalWorkerOptions.workerSrc=new URL('vendor/pdfjs/pdf.worker.min.js',location.href).href;
  const response=await fetch(output(path),{signal,cache:'no-store'});
  if(!response.ok)throw Error('PDF 读取失败');
  const bytes=new Uint8Array(await response.arrayBuffer());
  const boxes=proofBoxes(bytes);
  signal.throwIfAborted();
  const job=pdfjs.getDocument({data:bytes,isEvalSupported:false});
  try{
    const doc=await job.promise;
    const page=await doc.getPage(1);
    const {trim:[l,b,r,t],media:[,,w,h],margin}=boxes;
    const pt=72/25.4;
    const side=l+Math.min(18*pt,(r-l)/2,(t-b)/2);
    const corners=[];
    for(const [x,y] of [[0,0],[w-side,0],[0,h-b+l-side],[w-side,h-b+l-side]]){
      corners.push(await proofCrop(page,x,y,side,side,600/side,signal));
    }
    const meta=(await doc.getMetadata()).info?.Custom || {};
    const focus=[];
    for(const [i,fraction] of JSON.parse(meta.SAIGFocus||'[]')){
      // 每个被标记的边直接从 PDF 渲染一块局部，不向服务端或外部发送预览。
      const span=Math.min(90*pt,r-l,t-b,2*l);
      const posX=i<2?(i===0?l:r):l+(r-l)*fraction;
      const posY=i<2?h-t+(t-b)*fraction:(i===2?h-t:h-b);
      const patch=await proofCrop(page,posX-span/2,posY-span/2,span,span,440/span,signal);
      focus.push({i,fraction,patch});
    }
    const labelH=b-l;
    const labelW=Math.min(w,(Number(meta.SAIGLabelWidthMM)||(meta.SAIGEffectivePPI?390:181))*pt);
    const scale=Math.min(300/72,2500/labelW);
    const strip=await proofCrop(page,(w-labelW)/2,h-labelH,labelW,labelH,scale,signal);
    let label;
    if(meta.SAIGLabelWidthMM && labelW/labelH>10){
      // 只在校样窗口折行，同一次渲染的左右两半都保留。
      const split=Math.ceil(strip.width/2),stack=document.createElement('canvas');
      stack.width=split;stack.height=2*strip.height;
      const ctx=stack.getContext('2d');
      ctx.fillStyle='white';ctx.fillRect(0,0,stack.width,stack.height);
      ctx.drawImage(strip,0,0,split,strip.height,0,0,split,strip.height);
      ctx.drawImage(strip,split,0,strip.width-split,strip.height,0,strip.height,strip.width-split,strip.height);
      label=cropLabel(stack);
    }else label=cropLabel(strip);
    return {boxes,corners,label,meta,focus,start:100*(l-margin-Number(meta.SAIGMarkGapMM||0)*pt)/side,inset:100*l/side,band:100*margin/side};
  }finally{await job.destroy()}
}

function fillProof(host,{boxes,corners,label,meta,focus,start,inset,band}){
  const find=sel=>host.querySelector(sel);
  const frame=find('.cornerCrop'),switcher=find('.guideSwitch input');
  const buttons=[...host.querySelectorAll('.cornerBtns button')];
  const overlay=document.createElement('span');
  overlay.className='cornerGuides';
  const vertical=document.createElement('span');
  vertical.className='verticalGuide';
  overlay.append(vertical);
  overlay.style.setProperty('--inset',inset+'%');
  overlay.style.setProperty('--start',start+'%');
  overlay.style.setProperty('--band',band+'%');
  overlay.style.setProperty('--edge',(100*band/(100-inset+band))+'%');
  function select(i){
    buttons.forEach((button,k)=>button.setAttribute('aria-pressed',i===k));
    overlay.style.transform='scale('+(i%2?-1:1)+','+(i>1?-1:1)+')';
    frame.replaceChildren(corners[i],overlay);
    frame.setAttribute('aria-label',buttons[i].textContent+'角的 PDF 裁切线和出血区域');
  }
  frame.setAttribute('role','img');
  buttons.forEach((button,i)=>button.onclick=()=>select(i));
  const toggle=()=>{
    overlay.hidden=!switcher.checked;
    host.classList.toggle('guidesOff',!switcher.checked);
  };
  switcher.onchange=toggle;
  toggle();
  select(0);
  const mm=value=>+(value*25.4/72).toFixed(4);
  const size=([x,y,r,t])=>mm(r-x)+' × '+mm(t-y)+' mm';
  find('.bleedKey span').textContent=band?'每边出血 '+mm(boxes.margin)+' mm':'无出血（0 mm）';
  find('.bleedKey i').hidden=!band;
  find('.trimValue').textContent=size(boxes.trim);
  find('.bleedValue').textContent=size(boxes.bleed);
  find('.marginValue').textContent=mm(boxes.margin)+' mm';
  find('.mediaValue').textContent=size(boxes.media);
  if(meta.SAIGMarkMM)find('.markValue').textContent='黑色裁切线 · 每条 '+meta.SAIGMarkMM+' mm';
  if(meta.SAIGMarkGapMM){
    find('.gapKey').hidden=false;
    find('.gapKey span').textContent='线端到画面的空白 '+meta.SAIGMarkGapMM+' mm';
  }
  if(meta.SAIGMarkModel && Number(meta.SAIGMarkCount)===8){
    const audit=find('.markAudit');
    audit.hidden=false;
    audit.textContent=meta.SAIGMarkModel+' · 8/8 条线通过渲染复核';
    if(band)find('.bleedKey span').textContent='橙色宽 '+mm(boxes.margin)+' mm，沿内侧黑线裁切';
  }
  if(meta.SAIGEdgeModel && meta.SAIGEdgeModes && meta.SAIGCutNote){
    const magnification=Number(meta.SAIGUpscale);
    find('.edgeModel').textContent=meta.SAIGEdgeModel+' · 四边共 '+meta.SAIGBlocks+' 个取样块';
    find('.edgeUpscale').textContent=magnification>1?'FSRCNN 等比放大 '+magnification+' 倍，须校样':'分辨率达标，保留原像素';
    find('.edgeMethods').textContent=meta.SAIGEdgeModes;
    find('.edgeReview').textContent=meta.SAIGCutNote;
    find('.edgeReview').classList.toggle('needsCheck',meta.SAIGCutSides!=='-');
    find('.edgeReport').hidden=false;
    find('.markValue').textContent='裁切线长 '+meta.SAIGMarkMM+' mm，宽 '+meta.SAIGMarkStrokeMM+' mm';
  }
  find('.ppiValue').textContent=meta.SAIGEffectivePPI || '旧版文件未标注';
  find('.materialValue').textContent=meta.SAIGMaterial || '见上方原图';
  if(meta.SAIGPaperType){
    find('.paperLine').hidden=false;
    find('.paperValue').textContent=meta.SAIGPaperType;
  }
  if(meta.SAIGStock){
    find('.stockLine').hidden=false;
    find('.stockValue').textContent=meta.SAIGStock.replace(/ +(?=厚度)/,' · ');
  }
  find('.labelClip').replaceChildren(label);
  if(focus.length){
    for(const {i,fraction,patch} of focus){
      const tile=document.createElement('figure'),caption=document.createElement('figcaption'),frame=document.createElement('div');
      frame.className=i<2?'cutVertical':'cutHorizontal';
      caption.textContent=['左边','右边','上边','下边'][i]+' · '+(i<2?'从上往下 ':'从左往右 ')+Math.round(fraction*100)+'% 处';
      frame.append(patch);
      tile.append(frame,caption);
      find('.riskList').append(tile);
    }
    find('.riskPreviews').hidden=false;
  }
  find('.proofState').hidden=true;
  find('.proofBody').hidden=false;
}

async function showProof(host,path,id){
  clearProof(host);
  const controller=new AbortController();
  pendingProofs.set(host,controller);
  host.append(document.getElementById('proofTemplate').content.cloneNode(true));
  host.querySelector('.proofId').textContent=path.split('/').pop();
  host.querySelector('.proofLink').href=output(path);
  host.hidden=false;
  try{
    const proof=await renderProof(path,controller.signal);
    if(!controller.signal.aborted)fillProof(host,proof);
  }catch(error){
    if(controller.signal.aborted)return;
    console.warn('局部预览未加载',error);
    host.querySelector('.proofState').textContent='局部预览未加载，请打开原 PDF 核对四角和底部标注。';
  }
}


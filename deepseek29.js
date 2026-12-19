'use strict';
(() => {
  const fields=['id','name','w_mm','h_mm','bleed_mm','material','paper_type','gsm','thickness_mm'];
  const labels=['编号','物料','成品宽','成品高','出血','材质','纸张类型','克重','厚度'];
  const settings=$('settings'),dialog=$('aiDialog');
  const show=(id,msg,error=false)=>{
    $(id).textContent=msg;
    $(id).classList.toggle('error',error);
  };
  const call=(route,data={})=>api('deepseek/'+route,data);
  const buttons=['applyAi','applyBatch','exportAi'];
  function status(data){
    $('forgetKey').hidden=!data.ready;
    $('toSettings').textContent=data.ready?'密钥设置':'设置密钥';
    show('configState',data.ready?'已配置 · '+data.model:'当前未配置。手动出稿仍可使用。');
  }
  function openConfig(){
    if(dialog.open) dialog.close();
    settings.showModal();
    $('secret29').focus();
    show('configState','正在读取本机配置…');
    call('status').then(status).catch(e=>show('configState',e.message,true));
  }
  function openAi(){
    if(settings.open) settings.close();
    dialog.showModal();
    $('requirements').focus();
    if(!$('draft').hidden || $('extract').disabled)return;
    call('status').then(data=>{
      status(data);
      show('aiState',data.ready?'当前模型 · '+data.model:'请先点击「设置密钥」，验证后即可使用。');
    }).catch(e=>show('aiState',e.message,true));
  }
  $('aiStart').onclick=$('goAi').onclick=openAi;
  $('openSettings').onclick=$('toSettings').onclick=openConfig;
  document.querySelectorAll('.closeDialog').forEach(b=>b.onclick=()=>b.closest('dialog').close());
  settings.onclose=()=>{$('secret29').value='';};
  $('saveKey').onclick=async()=>{
    const key=$('secret29').value.trim();
    if(!key) return show('configState','请先粘贴第 29 题的 API Key。',true);
    $('saveKey').disabled=$('forgetKey').disabled=true;
    $('secret29').value='';
    show('configState','正在向 DeepSeek 验证…');
    try{
      const data=await call('configure',{key});
      status(data);
      show('configState','验证成功，已加密保存 · '+data.model);
    } catch(e){ show('configState',e.message,true); }
    finally{$('saveKey').disabled=$('forgetKey').disabled=false;}
  };
  $('forgetKey').onclick=async()=>{
    if(!confirm('清除本机第 29 题保存的密钥？'))return;
    try{status(await call('clear'));$('secret29').value='';}
    catch(e){show('configState',e.message,true);}
  };
  function unlock(){
    buttons.forEach(id=>$(id).disabled=!$('confirmed').checked);
  }
  function resetCheck(){
    $('confirmed').checked=false;
    unlock();
    show('draftError','');
  }
  $('confirmed').onchange=unlock;
  $('aiRows').oninput=resetCheck;
  $('requirements').oninput=()=>{
    $('draft').hidden=true;
    resetCheck();
    show('aiState','');
  };
  function render(rows){
    $('aiRows').replaceChildren();
    rows.forEach((row,i)=>{
      const tr=$('aiRows').insertRow();
      tr.className='materialRow';
      fields.forEach((field,j)=>{
        const input=document.createElement('input');
        input.setAttribute('aria-label','第'+(i+1)+'项'+labels[j]);
        input.value=row[field]??'';
        input.placeholder='待补充';
        if([2,3,4].includes(j)){
          input.type='number';input.step='any';
          input.min=j===4?0:10;input.max=j===4?100:5000;
        }
        input.required=j<6;
        if(j>=6)input.placeholder='选填';
        tr.insertCell().append(input);
      });
      if(row.note){
        const cell=$('aiRows').insertRow().insertCell();
        cell.colSpan=fields.length;
        cell.textContent='请核对 · '+row.note;
        cell.className='error';
      }
    });
    $('applyAi').hidden=rows.length!==1;
    $('draft').hidden=false;
    resetCheck();
  }
  $('extract').onclick=async()=>{
    const text=$('requirements').value.trim();
    if(!text) return show('aiState','请先输入制作要求。',true);
    $('draft').hidden=true;
    $('requirements').readOnly=$('extract').disabled=true;
    show('aiState','正在整理物料说明…');
    try{
      const data=await call('parse',{text});
      render(data.items);
      show('aiState','已整理 '+data.items.length+' 项。请对照原文逐项检查，纸张类型、克重、厚度选填。');
    }catch(e){ show('aiState',e.message,true); }
    finally{$('requirements').readOnly=$('extract').disabled=false;}
  };
  function reviewed(){
    const ids=new Set();
    return Array.from($('aiRows').querySelectorAll('.materialRow')).map((tr,i)=>{
      const row={};
      tr.querySelectorAll('input').forEach((field,j)=>{
        if(j>=6&&!field.value.trim())return;
        if(!field.value.trim()||!field.checkValidity()){
          field.focus();
          throw Error('请核对第 '+(i+1)+' 项的'+labels[j]+'。');
        }
        row[fields[j]]=field.type==='number'?field.valueAsNumber:field.value.trim();
      });
      if(ids.has(row.id.toLowerCase())) throw Error('重复编号 '+row.id+'，请核对。');
      ids.add(row.id.toLowerCase());
      return row;
    });
  }
  for(const id of buttons) $(id).onclick=()=>{
    if(!$('confirmed').checked)return;
    try{
      const rows=reviewed();
      if(id==='exportAi'){
        const url=URL.createObjectURL(new Blob([JSON.stringify(rows,null,2)],{type:'application/json'}));
        const a=link('尺寸表',url,true);
        a.download='尺寸表.json';
        a.click();
        setTimeout(()=>URL.revokeObjectURL(url),30000);
        return;
      }
      if(id==='applyAi'){
        if(source && $('itemId').value.trim().toLowerCase()!==rows[0].id.toLowerCase())
          throw Error('当前设计稿的物料编号与清单不符，请检查选稿或编号。');
        setMode(false);
        userSheet=rows;
        $('itemId').value=rows[0].id;
        matchSpec();
        invalidate();
        if(source)autoSingle();
      }else{
        setMode(true);
        clearBatch();
        batchSheets=[];
        aiBatchSheet=rows;
        prepareBatch();
        $('aiBatchInfo').hidden=false;
        $('aiBatchInfo').textContent='使用已确认的 '+rows.length+' 项物料。可重新选择尺寸表替换。';
      }
      dialog.close();
    }catch(e){show('draftError',e.message,true);}
  };
  if(location.hash==='#deepseek')openConfig();
})();


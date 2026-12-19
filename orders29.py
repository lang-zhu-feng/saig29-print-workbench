"""本机印刷工单。参数取自制作单，建议值只作起点。"""
import io, math, re, csv
from pathlib import Path
from PIL import Image
from superres29 import model
from edge29 import weights
import mark29
from stock29 import stock,name_extra

def crop_settings(w,h,bleed):
    length=max(w,h)
    mark,stroke,gap=(35,.48,4) if length>=3000 else (25,.36,3) if length>=1500 else (16,.25,2) if length>=500 else (10,.16,1)
    # 原留白至少为 3 mm 减去出血值。两倍留白不改变表内出血和成品框。
    clear=2*max(gap,3-bleed)
    return mark,stroke,bleed+clear

def suggestion(w,h,material):
    size=max(w,h)
    cloth=any(s in material for s in ('喷绘布','软膜','绷布','灯箱布','刀刮布'))
    if size>=3000:return (20 if cloth else 15),75
    if size>=1500:return (15 if cloth else 10),100
    if size>=500:return (10 if cloth or size>=1000 else 5),150
    return 3,300

def fmt(v):
    return ('%.6f'%float(v)).rstrip('0').rstrip('.')

def safe(text):
    return re.sub(r'[\x00-\x1f<>:"/\\|?*]+','-',str(text)).strip(' .')[:40]

def job_name(sp):
    parts=[sp['id'],safe(sp.get('name') or ''),safe(sp['material']),
           f"{fmt(sp['w_mm'])}x{fmt(sp['h_mm'])}mm",f"每边出血{fmt(sp['bleed_mm'])}mm"]
    parts[3:3]=[safe(v) for v in name_extra(stock(sp,sp['material']),sp['material'])]
    if sp.get('qty'):parts.append(str(sp['qty'])+'份')
    if sp.get('factor',1)>1:parts.append('AI'+str(sp['factor'])+'倍待校样')
    return '_'.join(x for x in parts if x)+'_印刷稿'

def plan(data,x,y,w,h,material):
    media=stock(data,material)
    suggested,default_ppi=suggestion(w,h,material)
    value=str(data.get('bleed_mm') if data.get('bleed_mm') is not None else '').strip()
    if value.lower() in ('','auto','自动'):
        b=suggested
        basis='按幅面和材质估算，交印前确认'
    else:
        try:b=float(value)
        except ValueError:raise ValueError('请填写每边出血毫米数或「自动」。')
        if not 0<=b<=100:raise ValueError('每边出血须在 0–100 mm 之间。')
        basis='按指定值'
        if data.get('increase_bleed') is True and 0<b<suggested:
            b=suggested
            basis='已按建议加大，交印前确认'
    threshold=str(data.get('min_ppi') or '').strip()
    if data.get('min_ppi')==0:threshold='0'
    try:target=float(threshold) if threshold else default_ppi
    except ValueError:raise ValueError('最低 PPI 请填写正数。')
    if not math.isfinite(target) or target<=0:raise ValueError('最低 PPI 请填写正数。')
    qty=str(data.get('qty','') if data.get('qty') is not None else '').strip()
    if qty and not re.fullmatch('[1-9][0-9]{0,6}',qty):raise ValueError('印数请填正整数，未知可留空。')
    original=max(x*25.4/w,y*25.4/h)
    factor=max(1,math.ceil((target-1e-7)/original))
    if factor>1 and (factor>4 or data.get('enhance',True) is not True):
        reason='超过 AI 4 倍上限，请提供更高清原稿。' if factor>4 else '请启用本机 AI 超分或换高清原稿。'
        raise ValueError(f"原稿 {original:.2f} PPI，低于{'表内要求' if threshold else '建议值'} {target:g} PPI。"+reason)
    px,py=x*factor,y*factor
    scale=min(w/px,h/py)
    def extended(n,size):return n+2*max(0,math.ceil(((size+2*b)/scale-n)/2-1e-7))
    if extended(px,w)*extended(py,h)>90000000:
        raise ValueError('预计含出血超过 9000 万像素，请换接近目标分辨率的原稿或联系印厂分幅。')
    weights()  # 整批预检时确认边缘模型可用
    mark29.weights()
    if factor>1:model(factor)
    mark,stroke,gap=crop_settings(w,h,b)
    sp=dict(id=str(data['id']).strip(),name=str(data.get('name') or '').strip(),material=material,
            w_mm=w,h_mm=h,bleed_mm=b,qty=qty,note=str(data.get('note') or '').strip(),factor=factor,
            width=x,height=y,original_ppi=round(original,2),ppi=round(original*factor,2),
            target=target,provided=bool(threshold),mark=mark,stroke=stroke,basis=basis,suggested=suggested)
    sp.update(media)
    sp['filename']=job_name(sp)+'.pdf'
    return sp

def csv_manifest(items):
    out=io.StringIO(newline='')
    writer=csv.writer(out)
    writer.writerow(['物料编号','名称','材质','纸张类型','克重（g/m²）','厚度（mm）','成品宽mm','成品高mm','每边出血mm','含出血宽mm','含出血高mm','印数','裁切线长mm','原稿PPI','输出PPI','AI超分','出血依据','制作备注','交印核对','本机边缘模型','AI出血方式','裁切复核','裁切线宽mm','裁切线复核模型','渲染通过条数','渲染最大偏差mm','文件名'])
    def cell(x):
        if isinstance(x,str) and x.lstrip().startswith(('=','+','-','@')):return "'"+x
        return x
    for s in items:
        ai=s.get('edge_ai') or {}
        media=stock(s,s['material'])
        w,h,b=s['w_mm'],s['h_mm'],s['bleed_mm']
        writer.writerow([cell(v) for v in (s['id'],s['name'],s['material'],media['paper_type'] or ('待确认' if media['paper_job'] else '不适用'),media['gsm'] or ('待确认' if media['paper_job'] else ''),media['thickness_mm'] or '待确认',fmt(w),fmt(h),fmt(b),fmt(w+2*b),fmt(h+2*b),
                        s['qty'] or '待确认',s['mark'],s['original_ppi'],s['ppi'],
                        f"{s['factor']}倍，须校样" if s['factor']>1 else '未使用',s['basis'],s['note'],
                        '按成品框原尺寸裁切，勿缩放整页。RGB，确认颜色与安装余量。',ai.get('model','旧版未记录'),ai.get('summary',''),ai.get('note',''),ai.get('stroke',s.get('stroke','')),ai['marks']['model'],ai['marks']['count'],ai['marks']['max_mm'],s['filename'])])
    return out.getvalue().encode('utf-8-sig')

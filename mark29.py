"""仅在本机渲染 PDF 的八个裁切标记。模型判断线形，毫米数独立实测。"""
import math, sys
from functools import lru_cache
from pathlib import Path
from threading import Lock
import numpy as np

VENDOR=Path(__file__).resolve().parent/'vendor'
VERSION='MarkMLP-1'
PT=72/25.4
LOCK=Lock()
if sys.platform=='win32':
    sys.path.insert(0,str(VENDOR/'pdfium'))

@lru_cache(maxsize=1)
def weights():
    try:
        import pypdfium2 as pdfium
        with np.load(VENDOR/'mark29/mark_v1.npz',allow_pickle=False) as f:
            params=tuple(f[k] for k in ('w','b','u','c'))
        if [p.shape for p in params]!=[(36,24),(24,),(24,1),(1,)] or not all(np.isfinite(p).all() for p in params):
            raise ValueError
        return pdfium,params
    except Exception as exc:
        raise ValueError('裁切复核模型不可用，请恢复 vendor/mark29 和 PDF 渲染组件。') from exc

def strip(page,mid,vertical,mark):
    # 用完整页的像素尺寸换算局部坐标，避免把整页向上取整的像素误差算作偏移。
    scale=24/PT
    pw,ph=page.get_size()
    width,height=math.ceil(pw*scale),math.ceil(ph*scale)
    sx,sy=width/pw*PT,height/ph*PT
    x,y=mid[0]*sx,mid[1]*sy
    dx,dy=(1.75,mark*.46) if vertical else (mark*.46,1.75)
    left,top=round(x-dx*sx),round(y-dy*sy)
    right,bottom=round(x+dx*sx),round(y+dy*sy)
    crop=tuple(max(0,(v-.25)/scale) for v in (left,height-bottom,width-right,top))
    bitmap=page.render(scale=scale,crop=crop,rev_byteorder=True,optimize_mode='print')
    try:
        # 橙色量带的红通道和白纸一样为 255，黑线读数不受量带影响。
        ink=1.-bitmap.to_numpy()[:,:,0].astype(float)/255
    finally:
        bitmap.close()
    return (ink,x-left,sx) if vertical else (ink.T,y-top,sy)

def measure(ink,target,ppm,stroke,params):
    w,b,u,c=params
    slices=np.array([a.mean(0) for a in np.array_split(ink,12)])
    pixels=np.arange(ink.shape[1])+.5-target
    mass=slices.sum(1)
    centers=(slices@pixels)/np.maximum(1e-6,mass)
    variance=(slices*(pixels-centers[:,None])**2).sum(1)/np.maximum(1e-6,mass)
    width=stroke*ppm
    features=np.stack([abs(centers)/ppm*4,mass/width-1,
                       np.sqrt(variance*12)/width-1],axis=1).reshape(1,36)
    logit=(np.maximum(0,features@w+b)@u+c).item()
    score=1/(1+math.exp(-max(-50,min(50,logit))))
    return score,float(np.max(abs(centers))/ppm)

def inspect_pdf(path,w,h,pad,mark,offset,stroke):
    pdfium,params=weights()
    results=[]
    with LOCK,pdfium.PdfDocument(str(path)) as doc:
        page=doc[0]
        for name,x,y,sx,sy in [('左上',pad,pad,-1,-1),('右上',pad+w,pad,1,-1),
                               ('左下',pad,pad+h,-1,1),('右下',pad+w,pad+h,1,1)]:
            for axis,dx,dy in [('横',sx,0),('竖',0,sy)]:
                mid=x+dx*(offset+mark/2),y+dy*(offset+mark/2)
                score,error=measure(*strip(page,mid,dy!=0,mark),stroke,params)
                if score<.5 or error>.10:
                    raise ValueError(f'{name}{axis}线未通过 PDF 渲染复核，检查缺线、重影或偏位。')
                results.append(dict(line=name+axis,offset_mm=round(error,4),score=round(score,5)))
    return dict(model=VERSION,count=len(results),max_mm=max(r['offset_mm'] for r in results),lines=results)

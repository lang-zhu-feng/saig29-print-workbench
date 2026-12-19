"""本地四边分类和出血生成。小型神经网络只参与边缘处理，不改动成品几何。"""
from functools import lru_cache
from pathlib import Path
import math
from PIL import Image, ImageOps

VERSION='EdgeMLP-1'
SIDES=('左','右','上','下')
MODES=('沿边延色','渐变延伸','纹理镜像','沿边延色')

@lru_cache(maxsize=1)
def weights():
    try:
        import numpy as np
        with np.load(Path(__file__).with_name('vendor')/'edge29'/'edge_v1.npz',allow_pickle=False) as f:
            layers=[f[n] for n in ('mu','sd','w1','b1','w2','b2')]
        if [x.shape for x in layers]!=[(16,),(16,),(16,24),(24,),(24,4),(4,)] or not all(np.isfinite(x).all() for x in layers) or (layers[1]<=0).any():
            raise ValueError('权重异常')
        return layers
    except (ImportError,OSError,KeyError,ValueError,EOFError) as err:
        raise ValueError('本机边缘模型不可用，已停止出稿。请检查 vendor/edge29 和 NumPy。') from err

def features(a):
    """输入每块 16×32 个亮度或色彩样本，第 0 行紧邻裁切位置。"""
    import numpy as np
    dy=np.diff(a,axis=1)
    dx=np.diff(a,axis=2)
    result=[np.ptp(a,axis=(1,2)),a.std(axis=(1,2))]
    for diff in (dy,dx):
        d=np.abs(diff)
        result.extend([d.mean((1,2)),d.max((1,2)),(d>12).mean((1,2)),
                       np.abs(np.diff(diff,axis=1)).mean((1,2)),
                       (d>50).mean((1,2))])
    result.extend([np.abs(dy.mean(1)).mean(1),np.abs(dy.mean((1,2))),
                   np.abs(dy[:,:6]).max((1,2)),np.abs(dx[:,:6]).max((1,2))])
    return np.stack(result,axis=1).astype('float32')

def classify(blocks):
    import numpy as np
    mu,sd,w1,b1,w2,b2=weights()
    hidden=np.tanh((features(blocks)-mu)/sd @ w1+b1)
    logits=hidden @ w2+b2
    if not np.isfinite(logits).all():
        raise ValueError('本机边缘模型推理失败，已停止出稿。')
    return np.argmax(logits,axis=1)

def edge_strip(img,i,depth):
    w,h=img.size
    if i==0:return img.crop((0,0,depth,h)).transpose(Image.Transpose.TRANSPOSE)
    if i==1:return ImageOps.flip(img.crop((w-depth,0,w,h)).transpose(Image.Transpose.TRANSPOSE))
    if i==2:return img.crop((0,0,w,depth))
    return ImageOps.flip(img.crop((0,h-depth,w,h)))

def analyse(img,scale,bleed,factor):
    weights()
    import numpy as np
    review=[]
    focus=[]
    methods=[]
    counts=[]
    # 在成品边缘内侧抽样。窄边保留至少一个区块，长边分块防止小细节被整幅平均。
    for i,side in enumerate(SIDES):
        length,span=img.size[::-1] if i<2 else img.size
        depth=min(span,max(8,math.ceil(min(8,max(2,bleed*.5))/scale)))
        n=min(512,max(1,math.ceil(length/48)))
        band=edge_strip(img,i,depth).resize((32*n,16),Image.Resampling.BOX)
        a=np.asarray(band,dtype=np.float32).reshape(16,n,32,3).transpose(1,3,0,2)
        # 取对比度最高的色彩通道，避免等亮度异色边缘漏检。
        blocks=a[np.arange(n),np.ptp(a,axis=(2,3)).argmax(1)]
        classes=classify(blocks)
        counts.append(n)
        if (classes==3).any():
            review.append(side)
            # 每边保留一个有代表性的高反差区块。以左上角为原点记录边上位置。
            hits=np.flatnonzero(classes==3)
            chosen=int(hits[np.ptp(blocks[hits],axis=(1,2)).argmax()])
            focus.append([i,round((chosen+.5)/n,7)])
        # 以整条边为单位决策，避免相邻块拼接出断层。
        if (classes==3).any():mode=3
        elif (classes==2).any():mode=2
        elif (classes==1).mean()>=.45:mode=1
        else:mode=0
        methods.append(MODES[mode] if bleed else '不补边')
    return dict(model=VERSION,methods=methods,review=review,focus=focus,blocks=counts,factor=factor)

def describe(report):
    groups={}
    for side,method in zip(SIDES,report['methods']):
        groups.setdefault(method,[]).append(side)
    return '，'.join(('四边' if len(sides)==4 else '、'.join(sides)+'侧')+name for name,sides in groups.items())

def cut_note(report):
    if not report['review']:return '未标出高风险边，交印前仍需校样'
    return '、'.join(report['review'])+'侧有贴边细节，请检查裁切位置'

def mark_width(stroke,report):
    # 提醒人工复核的画面加深对刀标记，保持原来 8 条线的中心、长度与间距。
    return round(stroke*1.25,4) if report['review'] else stroke

def _band(img,i,pad,mode):
    # 统一为由成品边缘向外的行方向。只有出血区使用预测的延展方式。
    import numpy as np
    span=img.width if i<2 else img.height
    depth=min(span,pad if mode=='纹理镜像' else 16 if mode=='渐变延伸' else 1)
    strip=edge_strip(img,i,depth)
    if mode=='纹理镜像':
        if depth==pad:return strip
        target=Image.new('RGB',(strip.width,pad))
        for y in range(0,pad,depth):
            target.paste(ImageOps.flip(strip) if (y//depth)%2 else strip,(0,y))
        return target
    line=strip.crop((0,0,strip.width,1))
    if mode!='渐变延伸' or depth<2:
        return line.resize((line.width,pad),Image.Resampling.NEAREST)
    a=np.asarray(strip,dtype=np.float32)
    slope=(a[0]-a[-1])/(depth-1)
    target=Image.new('RGB',(strip.width,pad))
    # 限制推算色差。按块计算，避免大幅面临时数组过大。
    step=max(1,262144//strip.width)
    for y in range(0,pad,step):
        d=np.arange(y+1,min(y+step,pad)+1,dtype=np.float32)[:,None,None]
        data=a[0]+np.clip(d*slope,-32,32)
        target.paste(Image.fromarray(np.clip(data.round(),0,255).astype('uint8')),(0,y))
    return target

def extend(img,horizontal,pad,methods):
    if not pad:return img
    w,h=img.size
    result=Image.new('RGB',(w+2*pad,h) if horizontal else (w,h+2*pad))
    result.paste(img,(pad,0) if horizontal else (0,pad))
    for i in ((0,1) if horizontal else (2,3)):
        band=_band(img,i,pad,methods[i])
        if i in (0,2):band=ImageOps.flip(band)
        if horizontal:band=band.transpose(Image.Transpose.TRANSPOSE)
        result.paste(band,((pad+w if i==1 else 0),(pad+h if i==3 else 0)))
    return result


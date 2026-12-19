"""FSRCNN 本机推理。只使用随包权重，分块处理亮度，保留彩色边缘。"""
import os
from functools import lru_cache
from pathlib import Path

# 避免在分块推理时启动过多的 BLAS 线程。
os.environ['OPENBLAS_NUM_THREADS']='1'
from PIL import Image

@lru_cache(maxsize=3)
def model(factor):
    try:
        import numpy as np
        path=Path(__file__).parent/'vendor'/'fsrcnn'/f'FSRCNN_x{factor}.npz'
        with np.load(path,allow_pickle=False) as weights:
            return dict(weights)
    except (ImportError,OSError,ValueError) as exc:
        raise ValueError('本机 AI 权重或 NumPy 缺失，请完整解压并安装 requirements.txt。') from exc

def predict(luma,factor,weights):
    import numpy as np
    a=luma[:,:,None].astype('float32')/255
    for i in range(1,9):
        f=weights['f'+str(i)]
        k,_,_,channels=f.shape
        if k>1:
            patches=np.lib.stride_tricks.sliding_window_view(a,(k,k),axis=(0,1))
            a=np.ascontiguousarray(patches.transpose(0,1,3,4,2)).reshape(*patches.shape[:2],-1)
        h,w,depth=a.shape
        a=(a.reshape(-1,depth) @ f.reshape(depth,channels)).reshape(h,w,channels)
        a+=weights['b'+str(i)]
        if i<8:
            neg=np.minimum(a,0)
            np.maximum(a,0,out=a)
            a+=neg*weights['alpha'+str(i)]
    y=a.reshape(h,w,factor,factor).transpose(0,2,1,3).reshape(h*factor,w*factor)
    return y*255

def enhance(image,factor):
    import numpy as np
    params=model(factor)
    width,height=image.size
    # 5×5 卷积和四层 3×3 卷积的感受野半径为 6。相邻块共享边界像素。
    src=np.pad(np.asarray(image.convert('L')),6,mode='symmetric')
    dest=image.resize((width*factor,height*factor),Image.Resampling.BICUBIC)
    for top in range(0,height,192):
        for left in range(0,width,192):
            right=min(left+192,width)
            bottom=min(top+192,height)
            y=predict(src[top:bottom+12,left:right+12],factor,params)
            box=tuple(i*factor for i in (left,top,right,bottom))
            tile=dest.crop(box)
            # 限制高反差边缘过冲，纯色区域保持原色。
            base=np.asarray(tile.convert('L'),dtype=np.float32)
            change=np.clip(y-base,-24,24)
            change[np.abs(change)<1.5]=0
            rgb=np.asarray(tile,dtype=np.float32)+change[:,:,None]
            dest.paste(Image.fromarray(np.clip(rgb.round(),0,255).astype('uint8')),box)
    return dest

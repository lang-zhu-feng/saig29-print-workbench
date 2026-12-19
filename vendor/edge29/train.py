"""在项目根目录执行 python -m vendor.edge29.train。只使用程序生成的训练图块。"""
import os
os.environ['OPENBLAS_NUM_THREADS']='1'
from pathlib import Path
import numpy as np
from edge29 import features

def examples(rng,n):
    # 平面色块、平滑过渡、连续纹理、切边高反差细节。
    x,y=np.meshgrid(np.arange(32),np.arange(16))
    data=[]
    for kind in range(4):
        for _ in range(n):
            base=rng.uniform(40,215)
            noise=rng.normal(0,rng.uniform(0,1.4),x.shape)
            if kind==0:
                a=np.full(x.shape,base)
                if rng.random()<.45:a[:,rng.integers(1,32):]=rng.uniform(0,255)
            elif kind==1:
                a=base+rng.choice([-1,1])*rng.uniform(.22,6)*(y-8)+rng.uniform(-1.8,1.8)*(x-16)
                if rng.random()<.38:
                    # 弱渐变包含低像素稿缩放后出现的台阶。
                    level=rng.choice([-1,1])*rng.uniform(.18,1.1)
                    a=base+level*(y//rng.integers(1,3))*2
                    noise*=.25
                elif rng.random()<.5:a=a+rng.uniform(-.08,.08)*(y-8)**2
            elif kind==2:
                a=base+rng.normal(0,rng.uniform(5,48),x.shape)
                if rng.random()<.6:a+=rng.uniform(4,44)*np.sin(x*rng.uniform(.1,2.5)+y*rng.uniform(.1,2))
            else:
                a=np.full(x.shape,base)
                for j in range(rng.integers(1,6)):
                    left=rng.integers(0,31);top=rng.integers(0,10)
                    end=min(32,left+rng.integers(1,18))
                    a[top:top+rng.integers(1,8),left:end]=base+(1 if base<128 else -1)*rng.uniform(45,170)
                if rng.random()<.3:a=(2*a+np.roll(a,1,axis=1)+np.roll(a,-1,axis=0))/4
            data.append(np.clip(a+noise,0,255).round().astype('float32'))
    return features(np.array(data)),np.repeat(np.arange(4),n)

if __name__=='__main__':
    rng=np.random.default_rng(2917)
    x,y=examples(rng,3000)
    test,labels=examples(rng,500)
    mu=x.mean(0);sd=x.std(0)+1e-5
    x=(x-mu)/sd
    test=(test-mu)/sd
    w=rng.normal(0,.25,(16,24)).astype('float32')
    b=np.zeros(24,'float32')
    v=rng.normal(0,.2,(24,4)).astype('float32')
    c=np.zeros(4,'float32')
    for epoch in range(100):
        for ix in np.array_split(rng.permutation(len(x)),80):
            a=x[ix]
            h=np.tanh(a@w+b)
            pred=h@v+c
            dz=np.exp(pred-pred.max(1,keepdims=True))
            dz/=dz.sum(1,keepdims=True)
            dz[np.arange(len(ix)),y[ix]]-=1
            dz*=.09/len(ix)
            dh=(dz@v.T)*(1-h*h)
            v-=h.T@dz
            c-=dz.sum(0)
            w-=a.T@dh
            b-=dh.sum(0)
    pred=(np.tanh(test@w+b)@v+c).argmax(1)
    print('synthetic held-out',np.mean(pred==labels))
    print(np.bincount(labels*4+pred,minlength=16).reshape(4,4))
    np.savez(Path(__file__).with_name('edge_v1.npz'),mu=mu,sd=sd,w1=w,b1=b,w2=v,b2=c)


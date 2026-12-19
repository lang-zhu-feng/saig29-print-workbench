"""以合成黑线截面训练裁切线分类器。训练过程不读取用户图片。"""
import numpy as np
from pathlib import Path
rng=np.random.default_rng(2929)

def samples(n):
    # 每条标记沿长度划为 12 段。模拟归一化线宽、偏移、断裂、斜线与重影。
    k=rng.integers(0,9,(n,1))
    center=rng.uniform(-.035,.035,(n,1))+rng.normal(0,.005,(n,12))
    mass=rng.uniform(.84,1.15,(n,1))+rng.normal(0,.022,(n,12))
    spread=rng.uniform(.80,1.24,(n,1))+rng.normal(0,.025,(n,12))
    shift=rng.choice([-1,1],size=(n,1))*rng.uniform(.15,1.5,(n,1))
    center+=shift*(k==3)+np.linspace(-1,1,12)*shift*(k==4)
    mass*=np.where(k==5,rng.uniform(0,.62,(n,1)),1.)
    mass*=np.where((k==6)&(abs(np.arange(12)-rng.integers(0,12,(n,1)))<=1),.04,1.)
    spread+=rng.uniform(.65,3,(n,1))*(k==7)
    mass+=rng.uniform(.45,1.8,(n,1))*(k==8)
    return np.stack((abs(center)*4,mass-1,spread-1),axis=2).reshape(n,36).astype('f'),(k<3).astype('f')

def predict(x):
    a=np.maximum(0,x@w+b)
    return a,1/(1+np.exp(-np.clip(a@u+c,-50,50)))

w=rng.normal(0,.18,(36,24)).astype('f')
b=np.zeros(24,'f')
u=rng.normal(0,.2,(24,1)).astype('f')
c=np.zeros(1,'f')
for i in range(1700):
    x,y=samples(256)
    a,p=predict(x)
    g=(p-y)/len(x)
    d=(g@u.T)*(a>0)
    for param,grad in zip((w,b,u,c),(x.T@d,d.sum(0),a.T@g,g.sum(0))):
        param-=.11*grad
x,y=samples(5000)
print('synthetic validation',np.mean((predict(x)[1]>.5)==y))
np.savez(Path(__file__).with_name('mark_v1.npz'),w=w,b=b,u=u,c=c)

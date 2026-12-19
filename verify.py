"""核对工作台生成的本地样稿。运行 python verify.py。"""
import json
from pathlib import Path
from PIL import Image,ImageDraw,ImageOps
from pypdf import PdfReader
import zlib,mark29
from engine import PT, _draw_info_label
from orders29 import job_name,crop_settings

base=Path(__file__).resolve().parent

def close(a,b):
    assert abs(a-b)<0.001,(a,b)

def check(sp):
    key=sp['id']
    w,h,b=sp['w_mm'],sp['h_mm'],sp['bleed_mm']
    path=base/'output'/(job_name(sp)+'.pdf')
    pdf=PdfReader(path)
    assert len(pdf.pages)==1 and pdf.metadata.title==key
    assert sp['material'] in pdf.metadata.subject
    page=pdf.pages[0]
    assert '/TrimBox' in page and '/BleedBox' in page
    t=[float(v)/PT for v in page.trimbox]
    box=[float(v)/PT for v in page.bleedbox]
    close(t[2]-t[0],w)
    close(t[3]-t[1],h)
    for i in range(4):close(box[i]-t[i],b if i>=2 else -b)
    c=page.get_contents().get_data().decode('ascii').splitlines()
    assert '/Artwork Do' in c[2] and '/Label Do' in c[3]
    close(float(c[0].split()[1]),PT)
    for a,exp in zip(map(float,c[1].split()[1:5]),[box[0],box[1],w+2*b,h+2*b]):close(a,exp)
    marks=[line.split() for line in c if line.endswith(' l S')]
    assert len(marks)==8
    assert pdf.metadata['/SAIGEdgeModel']=='EdgeMLP-1'
    assert int(pdf.metadata['/SAIGBlocks'])>=4 and int(pdf.metadata['/SAIGUpscale'])==1
    assert pdf.metadata['/SAIGEdgeModes'] and pdf.metadata['/SAIGCutNote']
    base_stroke=crop_settings(w,h,b)[1]
    actual_stroke=base_stroke*(1.25 if pdf.metadata['/SAIGCutSides']!='-' else 1)
    close(float(pdf.metadata['/SAIGMarkStrokeMM']),actual_stroke)
    close(float(c[5].split()[2]),actual_stroke)
    for x in (t[0],t[2]):
        for y in (t[1],t[3]):
            for axis in range(2):
                dx=-1 if x==t[0] else 1
                dy=-1 if y==t[1] else 1
                mark,stroke,off=crop_settings(w,h,b)
                want=[x+dx*off*axis,y+dy*off*(1-axis),x+dx*(off+mark)*axis,y+dy*(off+mark)*(1-axis)]
                assert any(all(abs(float(m[i])-v)<0.001 for i,v in zip([0,1,3,4],want)) for m in marks)
    resources=page['/Resources']['/XObject']
    label=resources['/Label']
    expected=Image.new('RGB',(label['/Width'],label['/Height']),'white')
    obj=resources['/Artwork']
    mw=float(c[2].split()[0])
    actual_ppi=25.4*float(obj['/Width'])/mw
    _draw_info_label(ImageDraw.Draw(expected),*expected.size,w,h,b,key,sp['material'],actual_ppi,sp)
    if '5mm雪弗板'==sp['material']:assert pdf.metadata['/SAIGThicknessMM']=='5'
    assert pdf.metadata['/SAIGStock']
    lw,_,_,lh,lx,ly=map(float,c[3].split()[1:7])
    assert 0<=lx and 0<=ly and lx+lw<=float(page.mediabox.width)/PT+.001
    close(float(pdf.metadata['/SAIGLabelWidthMM']),lw)
    assert lw>=.94*float(page.mediabox.width)/PT
    result=mark29.inspect_pdf(path,w,h,t[0],mark,off,actual_stroke)
    assert result['count']==8 and result['model']==pdf.metadata['/SAIGMarkModel']
    assert result['lines']==json.loads(pdf.metadata['/SAIGMarkResults'])
    bars=c[4].split(' re f')[:-1]
    assert len(bars)==(8 if b else 0)
    for bar in bars:
        x,y,bw,bh=map(float,bar.split()[-4:])
        if abs(bw-b)<.001 and abs(bh-mark)<.001 and min(abs(x-box[0]),abs(x-t[2]))<.001:
            close(max(box[1]-y-bh,y-box[3]),off-b)
        else:
            close(bw,mark)
            close(bh,b)
            close(min(abs(y-box[1]),abs(y-t[3])),0)
            close(max(box[0]-x-bw,x-box[2]),off-b)
    assert len(c)==15 and c[-1]=='Q' and not any(' h f' in ln for ln in c)
    # 独立对照原版间距，勿用生成函数返回值作为唯一依据。
    length=max(w,h)
    prev=4 if length>=3000 else 3 if length>=1500 else 2 if length>=500 else 1
    gap=2*max(prev,3-b)
    close(float(pdf.metadata['/SAIGMarkGapMM']),gap)
    for m in marks:
        x,y,x2,y2=[float(m[i]) for i in (0,1,3,4)]
        if x==x2:
            close(min(abs(x-t[0]),abs(x-t[2])),0)
            close(max(box[1]-y,y-box[3]),gap)
            close(min(y2-lh,float(page.mediabox.height)/PT-y2),10)
        else:
            close(y,y2)
            close(min(abs(y-t[1]),abs(y-t[3])),0)
            close(max(box[0]-x,x-box[2]),gap)
            close(min(x2,float(page.mediabox.width)/PT-x2),10)
    assert ly+lh<box[1] and ly+lh<t[1]-off-mark
    assert pdf.metadata['/SAIGMaterial']==sp['material']
    assert abs(float(pdf.metadata['/SAIGEffectivePPI'].split()[0])-actual_ppi)<.0051
    assert f'{w+2*b:g} × {h+2*b:g} mm' in pdf.metadata.subject
    assert expected.tobytes()==label.get_data()
    obj=resources['/Artwork']
    aw,ah=int(obj['/Width']),int(obj['/Height'])
    mw,sk1,sk2,mh,left,lower=map(float,c[2].split()[:6])
    assert sk1==sk2==0 and abs(mw/aw-mh/ah)<1e-9
    close(left+mw/2,t[0]+w/2)
    close(lower+mh/2,t[1]+h/2)
    assert 25.4*aw/mw+1e-6>=sp.get("min_ppi",0)
    assert mw+1e-5>=w+2*b and mh+1e-5>=h+2*b
    with Image.open(base/'designs'/(key+'.png')) as src:
        src=ImageOps.exif_transpose(src).convert('RGB')
    x,y=(aw-src.width)//2,(ah-src.height)//2
    assert x>=0 and y>=0 and 2*x+src.width==aw and 2*y+src.height==ah
    # 仅在核对本工具的大幅面 RGB 图层时设置与像素数对应的解码上限。
    assert aw*ah<=90000000 and obj['/Filter']=='/FlateDecode'
    decoder=zlib.decompressobj()
    pixels=memoryview(decoder.decompress(obj._data,aw*ah*3+1))
    assert decoder.eof
    assert len(pixels)==aw*ah*3
    for row in range(0,src.height,128):
        end=min(src.height,row+128)
        chunk=src.crop((0,row,src.width,end)).tobytes()
        for r in range(end-row):
            a=((y+row+r)*aw+x)*3
            n=src.width*3
            assert pixels[a:a+n]==chunk[r*n:(r+1)*n],(key,row+r)
    with Image.open(path.with_suffix('.png')) as im: im.verify()
    print(f"{key}  {w}×{h} mm  {b} mm  {25.4*aw/mw:.1f} PPI  OK",flush=True)

if __name__=='__main__':
    specs=json.loads((base/'尺寸表.json').read_text('utf8'))
    assert len({row['id'] for row in specs})==len(specs)==10
    for sp in specs:check(sp)


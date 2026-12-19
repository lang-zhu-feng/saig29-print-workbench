"""本地印前输出。PDF 嵌入原始像素，PNG 仅作预览。"""
import io, json, math, os, sys
from orders29 import crop_settings,job_name,plan
from superres29 import enhance
from stock29 import stock,stock_label
import edge29, mark29, tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps
from pypdf import PdfWriter, PdfReader
from pypdf.generic import (NameObject, NumberObject, DictionaryObject,
                           RectangleObject, DecodedStreamObject)

DPI = 300
PT = 72 / 25.4
# 标注单独位于裁切线下方。横版六栏，竖版分两行，窄幅小件保留逐行排版。
def label_size(page_w,w,h):
    width=min(page_w-4,page_w*.95)
    if width < 125:
        return width,max(25,width/3.6)
    if h>2.1*w:
        return width,width/2
    if h>w or width<300:
        return width,width/4.5
    return width,width/17.5


def spec_text(w,h,b,key,material,ppi):
    fmt=lambda x: f'{x:.6f}'.rstrip('0').rstrip('.')
    dim=lambda a,c: f'{fmt(a)} × {fmt(c)} mm'
    return [key,material,dim(w,h),f'{fmt(b)} mm',dim(w+2*b,h+2*b),f'{ppi:.2f}'.rstrip('0').rstrip('.')+' PPI']




def mm2px(mm):
    return round(mm / 25.4 * DPI)


def oriented_size(img):
    return img.size[::-1] if img.getexif().get(274, 1) in (5,6,7,8) else img.size


def check_ratio(x, y, w, h):
    # 仅容纳光栅图取整产生的单像素误差，绝不以变形补差。
    if min(x,y,w,h) <= 0 or abs(x*h-y*w) > max(w,h) + 1e-6:
        raise ValueError(f"原稿 {x} × {y} px 和成品 {w:g} × {h:g} mm 比例不符。"
                         f"请核对尺寸或换稿。若保持宽度，高度应为 {w*y/x:.3f} mm。")


def _image_ref(doc,img):
    stream=DecodedStreamObject()
    stream.set_data(img.tobytes())
    compressed=stream.flate_encode()
    compressed.update({
        NameObject('/Type'):NameObject('/XObject'),
        NameObject('/Subtype'):NameObject('/Image'),
        NameObject('/ColorSpace'):NameObject('/DeviceRGB'),
        NameObject('/BitsPerComponent'):NumberObject(8),
        NameObject('/Width'):NumberObject(img.width),
        NameObject('/Height'):NumberObject(img.height),
    })
    return doc._add_object(compressed)


def guide_layout(w,h,b,pad):
    mark,_,off=crop_settings(w,h,b)
    # 量带只占纸边。外侧齐出血框，内侧齐黑线中心，两端与黑线齐平。
    bars=[]
    if b:
        for x in (pad-b,pad+w):
            for y in (10,pad+h+off):bars.append((x,y,b,mark))
        for y in (pad-b,pad+h):
            for x in (10,pad+w+off):bars.append((x,y,mark,b))
    if w<45:return bars,None
    title=f'橙色出血 {b:g} mm   ·   沿黑线裁切   ·   成品 {w:g} × {h:g} mm' if b else f'无出血   ·   沿黑线裁切   ·   成品 {w:g} × {h:g} mm'
    font=_get_font(68)
    x,y,r,t=font.getbbox(title)
    tag=Image.new('RGB',(r-x+16,t-y+16),'white')
    d=ImageDraw.Draw(tag)
    d.text((8-x,8-y),title,font=font,fill='#172c48')
    if b:d.text((8-x,8-y),title.split('   ')[0],font=font,fill='#ae4a08')
    k=min((w-8)/tag.width,.60*mark/tag.height)
    tw,th=k*tag.width,k*tag.height
    return bars,(tag,((w+2*pad-tw)/2,10+(mark-th)/2,tw,th))

def guides(doc,page,w,h,b,pad,page_h):
    bars,tag=guide_layout(w,h,b,pad)
    commands=['q 1 0.72549 0.35686 rg']
    for x,y,bw,bh in bars:
        commands.append(f'{x:.8f} {page_h-y-bh:.8f} {bw:.8f} {bh:.8f} re f')
    if tag:
        image,(x,y,tw,th)=tag
        page['/Resources']['/XObject'][NameObject('/CutKey')]=_image_ref(doc,image)
        commands.append(f'{tw:.8f} 0 0 {th:.8f} {x:.8f} {page_h-y-th:.8f} cm /CutKey Do')
    return ' '.join(commands+['Q'])

def _save_pdf(path, data):
    art, label, scale, w, h, bleed, pad, item, material, review = data
    doc=PdfWriter()
    page_w=w+2*pad
    lw,lh=label_size(page_w,w,h)
    page_h=h+2*pad+lh
    page=doc.add_blank_page(width=page_w*PT,height=page_h*PT)
    left,bottom=pad,pad+lh
    def box(extra):
        return RectangleObject([(left-extra)*PT,(bottom-extra)*PT,
                                (left+w+extra)*PT,(bottom+h+extra)*PT])
    page.trimbox=box(0)
    page.bleedbox=box(bleed)
    page[NameObject('/Resources')]=DictionaryObject({
        NameObject('/XObject'):DictionaryObject({
            NameObject('/Artwork'):_image_ref(doc,art),
            NameObject('/Label'):_image_ref(doc,label),
        })
    })
    # 原图与补边使用相同像素比例。仅裁去出血框外多余像素。
    aw,ah=art.width*scale,art.height*scale
    x,y=left+(w-aw)/2,bottom+(h-ah)/2
    mark,stroke,off=crop_settings(w,h,bleed)
    stroke=edge29.mark_width(stroke,review)
    commands=[
        f"q {PT:.10f} 0 0 {PT:.10f} 0 0 cm",
        f"q {left-bleed:.8f} {bottom-bleed:.8f} {w+2*bleed:.8f} {h+2*bleed:.8f} re W n",
        f"{aw:.9f} 0 0 {ah:.9f} {x:.9f} {y:.9f} cm /Artwork Do Q",
        f"q {lw:.8f} 0 0 {lh:.8f} {(page_w-lw)/2:.8f} 0 cm /Label Do Q",
        guides(doc,page,w,h,bleed,pad,page_h),
        f"0 G {stroke} w",
    ]
    for cx,dx in [(left,-1),(left+w,1)]:
        for cy,dy in [(bottom,-1),(bottom+h,1)]:
            commands += [f"{cx+dx*off:.8f} {cy:.8f} m {cx+dx*(off+mark):.8f} {cy:.8f} l S",
                         f"{cx:.8f} {cy+dy*off:.8f} m {cx:.8f} {cy+dy*(off+mark):.8f} l S"]
    commands.append("Q")
    stream=DecodedStreamObject()
    stream.set_data("\n".join(commands).encode('ascii'))
    page[NameObject('/Contents')]=doc._add_object(stream)
    _,mat,trim,edge,full,ppi=spec_text(w,h,bleed,item,material,25.4/scale)
    media=review['stock']
    kind,stock_type,description=stock_label(media)
    doc.add_metadata({'/SAIGPaperType':media['paper_type'],'/SAIGGSM':media['gsm'],'/SAIGThicknessMM':media['thickness_mm'],
                      '/SAIGStock':description,'/Title':item,'/Subject':f'材质 {mat} | {kind} {stock_type} | {description} | 成品 {trim} | 四边各出血 {edge} | 含出血 {full} | 有效 {ppi} | RGB | 8 条裁切线',
                      '/SAIGEdgeModel':review['model'],'/SAIGEdgeModes':edge29.describe(review),
                      '/SAIGCutNote':edge29.cut_note(review),'/SAIGCutSides':''.join(review['review']) or '-',
                      '/SAIGFocus':json.dumps(review['focus']),'/SAIGBlocks':str(sum(review['blocks'])),'/SAIGUpscale':str(review['factor']),
                      '/SAIGMarkStrokeMM':str(stroke),'/SAIGMarkGapMM':f'{off-bleed:.6f}'.rstrip('0').rstrip('.'),'/SAIGLabelWidthMM':str(lw),'/SAIGMarkMM':str(mark),'/SAIGMaterial':material,'/SAIGEffectivePPI':ppi})
    with open(path,"wb") as output:
        doc.write(output)
    result=mark29.inspect_pdf(path,w,h,pad,mark,off,stroke)
    # 仅追加检查记录，页面对象、图像和绘制指令保持不变。
    doc.add_metadata({'/SAIGMarkModel':result['model'],'/SAIGMarkCount':str(result['count']),
                      '/SAIGMarkMaxMM':str(result['max_mm']),'/SAIGMarkResults':json.dumps(result['lines'])})
    with open(path,"wb") as output:
        doc.write(output)
    return result


# ── 字体缓存 ──
_FONT_CACHE: dict[int, ImageFont.FreeTypeFont] = {}

def _get_font(size: int = 18) -> ImageFont.FreeTypeFont:
    if size not in _FONT_CACHE:
        for cand in ["C:/Windows/Fonts/msyhbd.ttc",
                     "C:/Windows/Fonts/msyh.ttc",
                     "C:/Windows/Fonts/simsun.ttc",
                     "C:/Windows/Fonts/arial.ttf"]:
            try:
                _FONT_CACHE[size] = ImageFont.truetype(cand, size)
                return _FONT_CACHE[size]
            except Exception:
                continue
        _FONT_CACHE[size] = ImageFont.load_default()
    return _FONT_CACHE[size]


def _draw_info_label(draw, canvas_w, canvas_h, product_w, product_h,
                     bleed_mm, item_id, material, ppi, stock_data=None):
    values=spec_text(product_w,product_h,bleed_mm,item_id,material,ppi)
    kind,stock_type,description=stock_label(stock(stock_data or {},material))
    w,h=canvas_w,canvas_h
    ink=(18,32,49)
    accent=(26,67,122)
    def text(box,s,sz,color=ink):
        x,y,r,b=box
        for n in range(int(sz),8,-1):
            font=_get_font(n)
            a,t,c,d=draw.textbbox((0,0),s,font=font)
            if c-a<=r-x and d-t<=b-y:
                draw.text(((x+r-c-a)/2,(y+b-d-t)/2),s,font=font,fill=color)
                return
        raise ValueError('标注区域不足，请缩短物料编号或材质。')
    if w/h<4 and product_h>2.1*product_w:
        # 立柱整页显示时很窄。长尺寸各占一行，避免六栏缩成小字。
        text((.01*w,.012*h,.476*w,.118*h),item_id,h*.104,accent)
        text((.49*w,.012*h,.99*w,.118*h),kind+'  '+stock_type,h*.104)
        text((.01*w,.128*h,.99*w,.211*h),description,h*.082,accent)
        draw.rectangle((0,.41*h,w-1,.605*h),fill=(231,241,255))
        for i,(title,value) in enumerate(zip(['成品','每边出血','含出血'],values[2:5])):
            top=h*(.222+i*.193)
            text((.017*w,top,.293*w,top+.18*h),title,h*.131,accent)
            text((.30*w,top,.993*w,top+.18*h),value,h*.148)
        text((.01*w,.818*h,.99*w,.968*h),values[5]+'  ·  RGB  ·  8 条裁切线',h*.112,accent)
        return
    if w/h<4:
        lines=['编号  '+item_id,kind+'  '+stock_type,description,'成品  '+values[2],'每边出血  '+values[3],
               '含出血  '+values[4],values[5]+'    RGB    8 条裁切线']
        for i,s in enumerate(lines):
            text((6,h*(i+.36)/7.7,w-6,h*(i+1.22)/7.7),s,h*.10,accent if i==4 else ink)
        return
    # 六栏的两组各占半幅，网页可按同一分界折行显示原始 PDF 标注。
    titles=['物料编号',kind,'成品尺寸','每边出血','含出血尺寸','RGB · 8 条裁切线']
    wide=w/h>10
    row_h=h if wide else h/2
    group_w=w/2 if wide else w
    for i,title in enumerate(titles):
        group,j=divmod(i,3)
        left=group*group_w if wide else 0
        top=0 if wide else group*row_h
        ratios=(0,.245,.61,1) if group==0 else (0,.23,.67,1)
        x=left+group_w*ratios[j]
        r=left+group_w*ratios[j+1]
        tint=accent if i==3 else ink
        if i==3:
            draw.rectangle((x,top+.065*row_h,r,top+.915*row_h),fill=(231,241,255))
        if j and i!=4:
            draw.line((x,top+.135*row_h,x,top+.84*row_h),fill=(170,183,202),width=max(2,round(row_h*.012)))
        gap=row_h*.10
        if i==1:
            text((x+gap,top+.04*row_h,r-gap,top+.25*row_h),title,row_h*.19,accent)
            text((x+gap,top+.275*row_h,r-gap,top+.625*row_h),stock_type,row_h*.30)
            text((x+gap,top+.65*row_h,r-gap,top+.895*row_h),description,row_h*.21,accent)
            continue
        text((x+gap,top+.11*row_h,r-gap,top+.39*row_h),title,row_h*.218,accent)
        text((x+gap,top+.45*row_h,r-gap,top+.85*row_h),values[i],row_h*.35,tint)
    draw.line((0,h*.95,w-1,h*.95),fill=accent,width=max(2,round(row_h*.017)))


def check_ppi(pixels, width, height, minimum=None):
    effective=max(pixels[0]*25.4/width,pixels[1]*25.4/height)
    if minimum is not None and str(minimum).strip():
        try:
            target=float(minimum)
        except (ValueError,TypeError):
            raise ValueError("最低 PPI 请填写正数或留空。")
        if not math.isfinite(target) or target<=0:
            raise ValueError("最低 PPI 请填写正数或留空。")
        if effective+1e-7<target:
            raise ValueError(f"有效 {effective:.2f} PPI，低于表内要求 {target:g} PPI。请换高清原稿或复核尺寸。")
    return round(effective,2)


def build_print_file(design_path, product_w_mm, product_h_mm,
                     bleed_mm=3, material="157g铜版纸", item_id="BOM-001",factor=1,stock_data=None):
    w,h,b=product_w_mm,product_h_mm,bleed_mm
    with Image.open(design_path) as src:
        check_ratio(*oriented_size(src),w,h)
        img=ImageOps.exif_transpose(src)
    if img.has_transparency_data:
        rgba=img.convert("RGBA")
        img=Image.new("RGB",rgba.size,"white")
        img.paste(rgba,mask=rgba.getchannel("A"))
    else:
        img=img.convert("RGB")
    if factor>1:img=enhance(img,factor)
    scale=min(w/img.width,h/img.height)
    mx=max(0, math.ceil(((w+2*b)/scale-img.width)/2-1e-7))
    my=max(0, math.ceil(((h+2*b)/scale-img.height)/2-1e-7))
    if (img.width+2*mx)*(img.height+2*my)>90000000:
        raise ValueError("原图加出血后过大，请核对成品尺寸和出血。")
    review=edge29.analyse(img,scale,b,factor)
    review["stock"]=stock(stock_data or {},material)
    side=edge29.extend(img,True,mx,review["methods"])
    del img
    art=edge29.extend(side,False,my,review["methods"])
    del side
    mark,stroke,offset=crop_settings(w,h,b)
    stroke=edge29.mark_width(stroke,review)
    pad=offset+mark+10
    page_w=w+2*pad
    lw,lh=label_size(page_w,w,h)
    page_h=h+2*pad+lh
    label_h=360 if lw/lh>10 else 720 if lw/lh>4 else 1000
    label=Image.new("RGB",(round(label_h*lw/lh),label_h),"white")
    _draw_info_label(ImageDraw.Draw(label),*label.size,w,h,b,item_id,material,25.4/scale,review["stock"])
    # PNG 是预览，限制长边，避免展板尺寸强行栅格化成数亿像素。
    ppm=min(DPI/25.4,8000/max(page_w,page_h),math.sqrt(24000000/(page_w*page_h)))
    canvas=Image.new("RGB",(round(page_w*ppm),round(page_h*ppm)),"white")
    pw,ph=round((w+2*b)*ppm),round((h+2*b)*ppm)
    ratio=1/(scale*ppm)
    window=art.transform((pw,ph),Image.Transform.AFFINE,
                         (ratio,0,(art.width-pw*ratio)/2,0,ratio,(art.height-ph*ratio)/2),
                         resample=Image.Resampling.BICUBIC)
    canvas.paste(window,(round((pad-b)*ppm),round((pad-b)*ppm)))
    del window
    marker=ImageDraw.Draw(canvas)
    bars,tag=guide_layout(w,h,b,pad)
    for x,y,bw,bh in bars:
        x0,y0,x1,y1=[round(v*ppm) for v in (x,y,x+bw,y+bh)]
        if x1>x0 and y1>y0:marker.rectangle((x0,y0,x1-1,y1-1),fill=(255,185,91))
    if tag:
        title,(x,y,tw,th)=tag
        canvas.paste(title.resize((max(1,round(tw*ppm)),max(1,round(th*ppm))),Image.Resampling.LANCZOS),(round(x*ppm),round(y*ppm)))
    for x,dx in [(pad,-1),(pad+w,1)]:
        for y,dy in [(pad,-1),(pad+h,1)]:
            for sx,sy in [(dx,0),(0,dy)]:
                marker.line([(round((x+sx*t)*ppm),round((y+sy*t)*ppm))
                             for t in (offset,offset+mark)],
                            fill="black",width=max(1,round(stroke*ppm)))
    tag=label.resize((round(lw*ppm),round(lh*ppm)),Image.Resampling.LANCZOS)
    canvas.paste(tag,((canvas.width-tag.width)//2,canvas.height-tag.height))
    canvas.info["preview_dpi"]=ppm*25.4
    canvas.info["print_data"]=(art,label,scale,w,h,b,pad,item_id,material,review)
    canvas.info["edge_review"]={**review,"summary":edge29.describe(review),"note":edge29.cut_note(review),"stroke":stroke}
    return canvas


def audit_pdf(path, data):
    """重新读取落盘文件，核对成品框、四边出血、标签图层和裁切标记。"""
    art,label,scale,w,h,b,pad,key,material,review=data
    reader=PdfReader(path)
    if len(reader.pages)!=1 or reader.metadata.title!=key or material not in reader.metadata.subject:
        raise ValueError("成品编号或材质校验失败。")
    for key,field in [('/SAIGPaperType','paper_type'),('/SAIGGSM','gsm'),('/SAIGThicknessMM','thickness_mm')]:
        if reader.metadata.get(key)!=review['stock'][field]:raise ValueError('印刷纸张或厚度校验失败。')
    if reader.metadata.get('/SAIGStock')!=stock_label(review['stock'])[2]:raise ValueError('材料规格校验失败。')
    page=reader.pages[0]
    lw,lh=label_size(w+2*pad,w,h)
    for field,extra in [('/TrimBox',0),('/BleedBox',b)]:
        expected=[pad-extra,pad+lh-extra,pad+w+extra,pad+lh+h+extra]
        if field not in page or any(abs(float(a)/PT-v)>0.001 for a,v in zip(page[field],expected)):
            raise ValueError("PDF 成品框或出血框尺寸不符。")
    lines=page.get_contents().get_data().decode('ascii').splitlines()
    label_matrix=list(map(float,lines[3].split()[1:7]))
    if any(abs(a-v)>.001 for a,v in zip(label_matrix,[lw,0,0,lh,(w+2*pad-lw)/2,0])):
        raise ValueError('参数条位置校验失败。')
    images=page['/Resources']['/XObject']
    matrix=list(map(float,lines[2].split()[:6]))
    if (abs(matrix[0]/art.width-scale)>1e-8 or abs(matrix[3]/art.height-scale)>1e-8
        or matrix[1]!=0 or matrix[2]!=0 or '/Artwork Do' not in lines[2]
        or images['/Artwork']['/Width']!=art.width or images['/Artwork']['/Height']!=art.height):
        raise ValueError("PDF 图像比例校验失败。")
    mark,stroke,offset=crop_settings(w,h,b)
    stroke=edge29.mark_width(stroke,review)
    if (reader.metadata.get('/SAIGEdgeModel')!=edge29.VERSION or
        reader.metadata.get('/SAIGEdgeModes')!=edge29.describe(review) or
        reader.metadata.get('/SAIGCutNote')!=edge29.cut_note(review) or
        json.loads(reader.metadata['/SAIGFocus'])!=review['focus'] or
        int(reader.metadata['/SAIGBlocks'])!=sum(review['blocks']) or min(review['blocks'])<1 or
        float(reader.metadata['/SAIGMarkStrokeMM'])!=stroke):
        raise ValueError('四边模型结果或裁切参数核验失败。')
    if (reader.metadata.get('/SAIGMarkModel')!=mark29.VERSION or reader.metadata.get('/SAIGMarkCount')!='8'
        or len(json.loads(reader.metadata['/SAIGMarkResults']))!=8):
        raise ValueError('裁切线复核记录不完整。')
    clip=list(map(float,lines[1].split()[1:5]))
    if (any(abs(a-v)>.001 for a,v in zip(clip,[pad-b,pad+lh-b,w+2*b,h+2*b]))
        or abs(matrix[4]+matrix[0]/2-pad-w/2)>.001 or abs(matrix[5]+matrix[3]/2-pad-lh-h/2)>.001
        or matrix[0]+1e-6<w+2*b or matrix[3]+1e-6<h+2*b):
        raise ValueError('画面与出血框不对齐。')
    if lines[4].count(' re f')!=(8 if b else 0):raise ValueError('出血量带数量不符。')
    if len(lines)!=15 or lines[-1]!='Q' or not all(line.endswith(' l S') for line in lines[6:14]):
        raise ValueError("裁切区应仅有八条直线。")
    # 从落盘的出血框测量每条线内端的净距，避免把成品出血算入留白。
    bx,by,br,bt=[float(v)/PT for v in page.bleedbox]
    gap=float(reader.metadata['/SAIGMarkGapMM'])
    if gap<=0 or abs(gap-(offset-b))>.001:
        raise ValueError('裁切线间距记录有误。')
    for line in lines[6:14]:
        fields=line.split()
        x,y,ex,ey=[float(fields[i]) for i in (0,1,3,4)]
        distance=max(bx-x,x-br,by-y,y-bt)
        if abs(distance-gap)>.001:
            raise ValueError('裁切线距出血外缘的留白不符。')
        if abs(min(ex,w+2*pad-ex,ey-lh,lh+h+2*pad-ey)-10)>.001:
            raise ValueError('裁切线外端留白不符。')
    if abs(float(reader.metadata['/SAIGLabelWidthMM'])-lw)>.001:
        raise ValueError("标注宽度记录有误。")
    if lines[5]!=f'0 G {stroke} w':raise ValueError('裁切线线宽不符。')
    actual=[[float(l.split()[j]) for j in (0,1,3,4)] for l in lines if l.endswith(' l S')]
    for cx,dx in ((pad,-1),(pad+w,1)):
        for cy,dy in ((pad+lh,-1),(pad+lh+h,1)):
            for sx,sy in ((dx,0),(0,dy)):
                expected=(cx+sx*offset,cy+sy*offset,cx+sx*(offset+mark),cy+sy*(offset+mark))
                if not any(all(abs(a-v)<.001 for a,v in zip(line,expected)) for line in actual):
                    raise ValueError('裁切线长度或对位错误。')
    if (sum(s.endswith(' l S') for s in lines)!=8 or '/Label Do' not in lines[3]
        or images['/Label'].get_data()!=label.tobytes()):
        raise ValueError("PDF 裁切线或材质标注校验失败。")


def save_output(canvas,out_base):
    with tempfile.TemporaryDirectory(dir=Path(out_base).parent) as temp:
        draft=Path(temp)/'proof.pdf'
        result=_save_pdf(draft,canvas.info["print_data"])
        audit_pdf(draft,canvas.info["print_data"])
        draft.replace(out_base+".pdf")
        canvas.info["edge_review"]["marks"]=result
    dpi=canvas.info["preview_dpi"]
    canvas.save(out_base+".png","PNG",dpi=(dpi,dpi))


# ── 批处理 ──

def process_one(design_path: str, spec: dict, output_dir: str) -> dict:
    iid = spec["id"]
    product_w = spec["w_mm"]
    product_h = spec["h_mm"]
    bleed = spec.get("bleed_mm")
    material = spec.get("material") or spec["paper_type"]
    with Image.open(design_path) as src:
        sp=plan(spec,*oriented_size(src),product_w,product_h,material)
        bleed=sp["bleed_mm"]
    out_base = os.path.join(output_dir, job_name(sp))

    canvas = build_print_file(design_path, product_w, product_h,
                              bleed_mm=bleed, material=material, item_id=iid,factor=sp["factor"],stock_data=sp)
    save_output(canvas, out_base)

    return {"edge_ai": canvas.info["edge_review"], "id": iid, "size": f"{product_w}x{product_h}mm",
            "bleed": f"{bleed}mm", "material": material,
            "png": out_base + ".png", "pdf": out_base + ".pdf"}


def process_batch(specs_path: str, designs_dir: str, output_dir: str) -> list[dict]:
    with open(specs_path, "r", encoding="utf-8") as f:
        specs = json.load(f)
    results = []
    for spec in specs:
        iid = spec["id"]
        cand = None
        for ext in (".png", ".jpg", ".jpeg", ".bmp", ".tiff"):
            p = os.path.join(designs_dir, f"{iid}{ext}")
            if os.path.exists(p):
                cand = p
                break
        if cand:
            print(f"\n处理: {spec.get('name', iid)} [{iid}]  {spec['w_mm']}x{spec['h_mm']}mm  {spec['material']}")
            results.append(process_one(cand, spec, output_dir))
        else:
            print(f"\n跳过: {spec.get('name', iid)} — 设计稿缺失")
    return results


# ── CLI ──

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("用法:")
        print("  python engine.py batch")
        print("  python engine.py one <design> <w_mm> <h_mm> [bleed=3] [material] [id]")
        sys.exit(0)

    cmd = sys.argv[1]
    base = Path(__file__).resolve().parent

    if cmd == "batch":
        specs = base / "尺寸表.json"
        designs = base / "designs"
        out = base / "output"
        out.mkdir(parents=True, exist_ok=True)
        results = process_batch(str(specs), str(designs), str(out))
        print(f"\n===== 完成: {len(results)} / {10} =====")
        for r in results:
            print(f"  {r['id']}: {r['size']} {r['material']}")

    elif cmd == "one":
        if len(sys.argv) < 5:
            print("用法: python engine.py one <design> <w_mm> <h_mm> [bleed=3] [material] [id]")
            sys.exit(1)
        design = sys.argv[2]
        w = int(sys.argv[3])
        h = int(sys.argv[4])
        bleed = int(sys.argv[5]) if len(sys.argv) > 5 else 3
        mat = sys.argv[6] if len(sys.argv) > 6 else "157g铜版纸"
        iid = sys.argv[7] if len(sys.argv) > 7 else "CUSTOM"
        out = str(base / "output")
        os.makedirs(out, exist_ok=True)
        r = process_one(design, {"id": iid, "w_mm": w, "h_mm": h,
                                  "bleed_mm": bleed, "material": mat, "name": "自定义"}, out)
        print(f"\n完成: {r['pdf']}")
"""从尺寸参数在本地生成测试色块。不会读取或覆盖已有设计图。"""
from pathlib import Path
import json
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent
SIZES = [(12000,6000), (12000,2400), (2400,9600), (2400,9600),
         (9000,3750), (4800,7200), (6400,2400), (5400,8100), (9600,6400), (5040,2520)]

def draw_test(path, size, label, index, thumb=None):
    path.parent.mkdir(exist_ok=True)
    if path.exists():
        return
    w,h = size
    u = min(w,h)
    image = Image.new('RGB', size, ['#213957','#146556','#734526'][index%3])
    draw = ImageDraw.Draw(image)
    draw.rectangle((u*.05,u*.05,w-u*.05,h-u*.05), outline='#98c8da', width=max(1,u//180))
    draw.rectangle((u*.1,u*.13,u*.33,u*.17),fill='#f5bd59')
    for j in range(7):
        draw.rectangle((u*(.1+j*.1),h-u*.23,u*(.2+j*.1),h-u*.13),fill=(j*40,)*3)
    draw.text((u*.1,h*.44),label,font=ImageFont.load_default(size=int(u*.115)),fill='white')
    draw.text((u*.1,h*.61),f'TEST   {w} x {h} px',font=ImageFont.load_default(size=max(9,int(u*.044))),fill='white')
    image.save(path)
    if thumb and not thumb.exists():
        thumb.parent.mkdir(exist_ok=True)
        image.thumbnail((640,640))
        image.save(thumb)

if __name__ == '__main__':
    rows=json.loads((ROOT/'尺寸表.json').read_text('utf-8-sig'))
    for i,(row,size) in enumerate(zip(rows,SIZES)):
        key=f'BOM-A{i+1}'
        if row['id']!=key or row['w_mm']*size[1]!=row['h_mm']*size[0]:
            raise ValueError('请使用随附的示例尺寸表生成测试图。')
        draw_test(ROOT/'designs'/f'{key}.png',size,key,i,ROOT/'thumbs'/f'{key}.png')
    for i in range(1,5):
        draw_test(ROOT/'AI放大试用'/f'AI-{i}.png',(400*i,200*i),f'AI-{i}',i)

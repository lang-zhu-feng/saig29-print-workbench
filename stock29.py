"""按制作单记录纸张和材料规格。克重与厚度是两个独立值。"""
import re
from decimal import Decimal

_UNITS={'gsm':r'(?:g\s*/?\s*m[²2]|gsm|克/平方米|克每平方米|克|g)',
        'thickness_mm':r'(?:mm|毫米|μm|µm|微米|um)'}
_LABEL={'gsm':'克重','thickness_mm':'厚度'}
_NUM=r'(?:\d+(?:\.\d+)?|\.\d+)'
def clean_number(value,field):
    raw='' if value is None else str(value).strip()
    if raw in ('','待确认','不适用','—','-'):return ''
    m=re.fullmatch(r'('+_NUM+r')\s*('+_UNITS[field]+r')?',raw,re.I)
    if not m or len(raw)>32:raise ValueError(_LABEL[field]+'请填正数，克重按 g/m²，厚度按 mm。')
    n=Decimal(m[1])
    if (m[2] or '').lower() in ('μm','µm','微米','um'):n/=1000
    if n<=0:raise ValueError(_LABEL[field]+'必须大于零，未知请留空。')
    return format(n.normalize(),'f')

def stock(data,material):
    paper=str(data.get('paper_type') or '').strip()
    if paper in ('不适用','待确认','—','-'):paper=''
    if len(paper)>24 or re.search(r'[\x00-\x1f<>]',paper):raise ValueError('纸张类型最多填写 24 个字，请勿换行。')
    base=material.strip()
    result={}
    for field,unit in _UNITS.items():
        n=clean_number(data.get(field),field)
        def take_value(m):
            nonlocal n
            v=clean_number(m[0],field)
            if n and n!=v:raise ValueError('材质与纸张规格中的'+_LABEL[field]+'不一致，请核对。')
            n=v
            return ''
        pattern=r'(?<![\d.\-])'+_NUM+r'\s*'+unit+r'(?![A-Za-z])'
        base=re.sub(pattern,take_value,base,flags=re.I).strip(' /，,·()（）')
        paper=re.sub(pattern,take_value,paper,flags=re.I).strip(' /，,·()（）')
        result[field]=n
    is_paper=bool(re.search(r'纸$|白卡$|黑卡$|铜版$|双胶$|卡纸$',base))
    if not paper and is_paper and base not in ('纸','纸张','纸质','卡纸'):paper=base
    if paper and re.fullmatch(r'(铜版纸|双胶纸|白卡纸?|牛皮纸|哑粉纸|哑光铜版纸|特种纸)',base) and paper.removesuffix('纸')!=base.removesuffix('纸'):
        raise ValueError('材质和纸张类型不一致，请核对或将材质填为“纸张”。')
    result['paper_type']=paper
    result['paper_job']=bool(paper or is_paper or base in ('纸张','纸质','卡纸'))
    result['base']=base or material
    return result

def stock_label(s):
    paper=s['paper_type']
    base=s['base']
    if s['paper_job']:
        title='纸张类型'
        if not paper:paper=base if base not in ('纸','纸张','纸质') else '待确认'
        if base not in ('纸','纸张','纸质','卡纸') and base.removesuffix('纸')!=paper.removesuffix('纸'):
            paper=base+' / '+paper
    else:
        title='印刷材质'
        paper=base
    details=[]
    if s['gsm'] or s['paper_job']:
        details.append('克重 '+(s['gsm']+' g/m²' if s['gsm'] else '待确认'))
    details.append('厚度 '+(s['thickness_mm']+' mm' if s['thickness_mm'] else '待确认'))
    return title,paper,'    '.join(details)

def name_extra(s,material):
    # 保留已含单位的旧文件名，补充单独列中给出的规格。
    values=[]
    if s['paper_type'] and s['paper_type'] not in material:values.append(s['paper_type'])
    for key,unit in [('gsm','gsm'),('thickness_mm','mm')]:
        if s[key] and not re.search(_NUM+r'\s*'+_UNITS[key],material,re.I):
            values.append(s[key]+unit)
    return values

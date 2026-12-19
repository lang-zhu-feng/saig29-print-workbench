"""把本地表格转换为尺寸记录，不执行公式。"""
import csv
import io
import json
from zipfile import ZipFile,BadZipFile

COLUMNS={
    '纸张类型':'paper_type','纸张':'paper_type','纸张种类':'paper_type','纸型':'paper_type','纸类':'paper_type',
    '克重':'gsm','纸张克重':'gsm','纸重':'gsm','纸张克重g/m²':'gsm','纸张克重g/m2':'gsm',
    '克重g/m²':'gsm','克重g/m2':'gsm','克重g':'gsm','克重gsm':'gsm','纸张克重g':'gsm',
    '纸张厚度':'thickness_mm','厚度':'thickness_mm','厚度mm':'thickness_mm','纸张厚度mm':'thickness_mm',
    '板厚mm':'thickness_mm','板厚':'thickness_mm','厚度毫米':'thickness_mm','纸厚mm':'thickness_mm',
    '物料编号':'id','编号':'id','物料名称':'name','物料':'name','名称':'name',
    '成品宽mm':'w_mm','成品高mm':'h_mm','宽mm':'w_mm','高mm':'h_mm',
    '每边出血mm':'bleed_mm','出血mm':'bleed_mm','材质':'material','最低ppi':'min_ppi',
    '印数份':'qty','印数':'qty','数量':'qty','份数':'qty','制作备注':'note','备注':'note'
}

def key_for(name):
    key=str(name or '').lower().translate(str.maketrans('','',' ()（）'))
    return COLUMNS.get(key,key)

def normalize(rec):
    if not str(rec.get('material') or '').strip() and rec.get('paper_type'):
        rec['material']=str(rec['paper_type']).strip()
    return rec

def read_sheet(content, kind):
    if not 0<len(content)<=4*1024*1024:
        raise ValueError('表格为空或超过 4 MB，请仅保留物料行。')
    if kind=='xlsx':
        try:
            import openpyxl
        except ImportError:
            raise ValueError('本机没有 openpyxl，请将尺寸表另存为 CSV 后导入。')
        try:
            with ZipFile(io.BytesIO(content)) as z:
                if sum(f.file_size for f in z.infolist())>32000000:
                    raise ValueError('表格内容过大，请用精简模板。')
            wb=openpyxl.load_workbook(io.BytesIO(content),read_only=True,data_only=False,keep_links=False)
            try:
                ws=wb.worksheets[0]
                if (ws.max_column or 0)>100 or (ws.max_row or 0)>10001:
                    raise ValueError('请只保留尺寸表数据，最多 100 列、10000 条物料。')
                rows=list(ws.values)
            finally:
                wb.close()
        except (BadZipFile,KeyError,IndexError,OSError,TypeError) as exc:
            raise ValueError('请使用有效的 .xlsx 文件。') from exc
    else:
        try:
            text=content.decode('utf-8-sig')
        except UnicodeDecodeError:
            text=content.decode('gb18030')
        if kind=='json':
            rows=json.loads(text)
            if not isinstance(rows,list) or not all(isinstance(r,dict) for r in rows):
                raise ValueError('JSON 尺寸表应为物料数组。')
            return [normalize({key_for(k):v for k,v in row.items()}) for row in rows]
        if kind!='csv':
            raise ValueError('请使用 CSV、XLSX 或 JSON 尺寸表。')
        rows=list(csv.reader(io.StringIO(text,newline='')))
    if not rows:
        raise ValueError('尺寸表为空。')
    columns=[]
    for col in rows[0]:
        columns.append(key_for(col))
    for key in ('paper_type','gsm','thickness_mm'):
        if columns.count(key)>1:raise ValueError('纸张类型、克重或厚度列重复。')
    for key,label in [('id','物料编号'),('w_mm','成品宽mm'),('h_mm','成品高mm'),('material','材质')]:
        if key=='material' and 'paper_type' in columns and key not in columns:continue
        if columns.count(key)!=1:
            raise ValueError(f'需要一列「{label}」，请对照模板检查列名和毫米单位。')
    for key in ('bleed_mm','qty','note','name'):
        if columns.count(key)>1:raise ValueError('出血、数量、备注或名称列重复。')
    if columns.count('min_ppi')>1:
        raise ValueError('最低 PPI 列重复。')
    result=[]
    for i,row in enumerate(rows[1:],2):
        rec={k:str(v).strip() if v is not None else '' for k,v in zip(columns,row) if k in COLUMNS.values()}
        if not any(rec.values()):continue
        if any(v.startswith('=') for v in rec.values()):
            raise ValueError(f'第 {i} 行有公式，请先粘贴为值再导入。')
        result.append(normalize(rec))
    return result


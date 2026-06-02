import pandas as pd
from docx import Document
from pathlib import Path

def load_goods_from_docx(docx_path=None):
    if docx_path is None:
        docx_path = Path(__file__).parent / '附件1.docx'
    else:
        docx_path = Path(docx_path)
    if not docx_path.exists():
        raise FileNotFoundError(f"❌ 未找到文件：{docx_path}")
    doc = Document(str(docx_path))
    goods = []
    print("🔍 开始解析附件1.docx...")
    for table in doc.tables:
        for r_idx, row in enumerate(table.rows):
            cells = [cell.text.strip() for cell in row.cells]
            if r_idx == 0 or len(cells) < 5: continue
            try:
                gid = cells[0]
                gtype = cells[1]
                dim_str = cells[2].replace(' ', '').replace('cm', '')
                dims = dim_str.split('×')
                if len(dims) != 3: continue
                l, w, h = float(dims[0]), float(dims[1]), float(dims[2])
                m = float(cells[3].replace('kg', '').strip())
                qty = int(cells[4])
                fragile = '易碎件' in gtype
                directional = '定向件' in gtype
                for i in range(qty):
                    goods.append({
                        'id': f"{gid}_{i+1}",
                        'l': l, 'w': w, 'h': h,
                        'm': m,
                        'type': gtype,
                        'fragile': fragile,
                        'directional': directional,
                        'volume': l * w * h
                    })
            except: continue
    print(f"✅ 成功加载 {len(goods)} 件货物")
    return goods

def load_trucks():
    return [
        {'id': 1, 'length': 1200, 'width': 230, 'height': 230, 'cost': 450, 'max_weight': 15000},
        {'id': 2, 'length': 1700, 'width': 230, 'height': 230, 'cost': 700, 'max_weight': 25000}
    ]

def load_validation_xlsx(xlsx_path=None):
    if xlsx_path is None:
        xlsx_path = Path(__file__).parent / '附件2：验证数据集.xlsx'
    else:
        xlsx_path = Path(xlsx_path)
    if not xlsx_path.exists():
        raise FileNotFoundError(f"❌ 未找到文件：{xlsx_path}")
    df = pd.read_excel(str(xlsx_path))
    goods = []
    for _, row in df.iterrows():
        try:
            goods.append({
                'id': str(row.iloc[0]),
                'l': float(row.iloc[1]), 'w': float(row.iloc[2]), 'h': float(row.iloc[3]),
                'm': float(row.iloc[4]),
                'type': str(row.iloc[5]) if len(row) > 5 else 'G1',
                'fragile': '是' in str(row.iloc[6] if len(row) > 6 else ''),
                'directional': '是' in str(row.iloc[7] if len(row) > 7 else ''),
                'volume': float(row.iloc[1]) * float(row.iloc[2]) * float(row.iloc[3])
            })
        except: continue
    print(f"✅ 成功加载验证数据集 {len(goods)} 件货物")
    return goods

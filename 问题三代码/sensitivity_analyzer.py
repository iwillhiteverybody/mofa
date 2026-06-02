import numpy as np
import pandas as pd
import os
from multi_truck_optimizer import multi_truck_optimize

def sensitivity_analysis(goods, trucks, param_name, values, output_dir=r"C:\Users\18437\Desktop\问题三结果"):
    os.makedirs(output_dir, exist_ok=True)
    results = []
    for v in values:
        params = {'lambda': 0.5, 'rho0': 0.8, 'p_max': 500, 'delta': 3}
        params[param_name] = v
        sol = multi_truck_optimize(goods, trucks, target='min_cost', params=params)
        total_cost = sum(v['truck']['cost'] for v in sol)
        util_vol = np.mean([len(v['items'])/10 for v in sol]) if sol else 0
        results.append((v, len(sol), total_cost, util_vol))
    # 保存为Excel
    df = pd.DataFrame(results, columns=[param_name, '车辆数', '总成本', '平均利用率'])
    excel_path = os.path.join(output_dir, f"参数敏感性分析_{param_name}.xlsx")
    df.to_excel(excel_path, index=False)
    print(f"✅ 参数敏感性分析表格已保存至：{excel_path}")
    return results

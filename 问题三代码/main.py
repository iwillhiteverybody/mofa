from data_loader import load_goods_from_docx, load_trucks, load_validation_xlsx
from multi_truck_optimizer import multi_truck_optimize
from visualizer import visualize_packing
from sensitivity_analyzer import sensitivity_analysis
import os
from pathlib import Path

if __name__ == "__main__":
    output_dir = r"C:\Users\18437\Desktop\问题三结果"
    os.makedirs(output_dir, exist_ok=True)
    print("=== MathorCup D题 问题三代码（全部结果保存至指定文件夹）===")
    print(f"输出文件夹：{output_dir}")

    goods = load_goods_from_docx()
    trucks = load_trucks()
    print(f"加载货物 {len(goods)} 件，车型 2 种")

    print("\n【问题一 单车型结果】")
    sol1 = multi_truck_optimize(goods, [trucks[0]], target='min_vehicles')
    sol2 = multi_truck_optimize(goods, [trucks[1]], target='min_vehicles')
    print(f"车型1: {len(sol1)}辆  车型2: {len(sol2)}辆")

    print("\n【问题二 多车型混合】")
    sol_min_veh = multi_truck_optimize(goods, trucks, target='min_vehicles')
    sol_min_cost = multi_truck_optimize(goods, trucks, target='min_cost')
    print(f"目标1(车辆最少): {len(sol_min_veh)}辆  总成本 {sum(v['truck']['cost'] for v in sol_min_veh)}元")
    print(f"目标2(成本最低): {len(sol_min_cost)}辆  总成本 {sum(v['truck']['cost'] for v in sol_min_cost)}元")

    visualize_packing(sol_min_cost, output_dir)

    print("\n【参数敏感性分析】")
    results = sensitivity_analysis(goods, trucks, 'lambda', [0.3, 0.5, 0.7], output_dir)

    print("\n【附件2 更大规模验证】")
    val_goods = load_validation_xlsx()
    val_sol = multi_truck_optimize(val_goods, trucks, target='min_cost')
    print(f"验证数据集完成：使用 {len(val_sol)}辆车")

    print(f"\n=== 全部完成！所有结果已保存至 {output_dir} ===")
    print("请打开该文件夹查看 3D图片 + Excel表格")

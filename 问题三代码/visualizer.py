import matplotlib.pyplot as plt
from mpl_toolkits.mplot3d import Axes3D
import os
from pathlib import Path

# ==================== 彻底解决中文显示警告 ====================
import matplotlib
matplotlib.rcParams['font.sans-serif'] = ['Microsoft YaHei', 'SimHei', 'SimSun', 'Noto Sans CJK SC']
matplotlib.rcParams['axes.unicode_minus'] = False
# =======================================================

def visualize_packing(vehicle_list, output_dir=r"C:\Users\18437\Desktop\问题三结果"):
    os.makedirs(output_dir, exist_ok=True)
    for idx, veh in enumerate(vehicle_list):
        fig = plt.figure()
        ax = fig.add_subplot(111, projection='3d')
        for item in veh['items']:
            x, y, z = item.x, item.y, item.z
            l, w, h = item.orientation
            ax.bar3d(x, y, z, l, w, h, alpha=0.6)
        ax.set_title(f"车辆 {idx+1} ({veh['truck']['id']}型)")
        save_path = os.path.join(output_dir, f"result_truck_{idx+1}.png")
        plt.savefig(save_path)
        plt.close()
    print(f"✅ 3D可视化图已全部保存至：{output_dir}（中文标题已正常显示，无警告）")

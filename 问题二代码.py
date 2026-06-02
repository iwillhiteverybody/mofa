from __future__ import annotations
import csv
import math
import os
import time
import itertools
from dataclasses import dataclass, field
from collections import Counter
from typing import List, Dict, Tuple

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Patch
from mpl_toolkits.mplot3d.art3d import Poly3DCollection

OUTPUT_DIR = r"C:\Users\18437\Desktop\DMC2603982 计算结果\问题二计算结果"

TOP_CLEARANCE_CM = 3.0
EPS = 1e-9
MAX_LAYERS = 5

VEHICLE_TYPES = {
    "车型1": {"L": 420.0, "W": 210.0, "H": 220.0, "max_weight": 6000.0, "cost": 450.0},
    "车型2": {"L": 680.0, "W": 245.0, "H": 250.0, "max_weight": 10000.0, "cost": 700.0},
}

GOODS = [
    {"group": "G1", "kind": "standard",    "dims": (60.0, 40.0, 30.0), "weight": 12.0, "qty": 800},
    {"group": "G2", "kind": "standard",    "dims": (50.0, 35.0, 25.0), "weight": 8.0,  "qty": 1000},
    {"group": "G3", "kind": "fragile",     "dims": (70.0, 50.0, 40.0), "weight": 15.0, "qty": 300},
    {"group": "G4", "kind": "directional", "dims": (80.0, 60.0, 50.0), "weight": 25.0, "qty": 400},
    {"group": "G5", "kind": "directional", "dims": (40.0, 40.0, 60.0), "weight": 18.0, "qty": 500},
]

COLORS = {
    "G1": "#4C78A8",
    "G2": "#F58518",
    "G3": "#54A24B",
    "G4": "#E45756",
    "G5": "#B279A2"
}

GROUP_LABELS = {
    "G1": "G1 标准件",
    "G2": "G2 标准件",
    "G3": "G3 易碎件",
    "G4": "G4 定向件",
    "G5": "G5 定向件"
}


@dataclass
class PlacementBox:
    group: str
    x: float
    y: float
    z: float
    l: float
    w: float
    h: float


@dataclass
class VehicleLoad:
    vehicle_id: str
    vehicle_type: str
    placements: List[PlacementBox] = field(default_factory=list)
    used_weight: float = 0.0
    used_volume: float = 0.0
    group_counts: Dict[str, int] = field(default_factory=dict)
    cost: float = 0.0


def ensure_output_dir():
    os.makedirs(OUTPUT_DIR, exist_ok=True)


def out_path(name: str) -> str:
    return os.path.join(OUTPUT_DIR, name)


def get_good(group: str) -> Dict:
    for g in GOODS:
        if g["group"] == group:
            return g
    raise KeyError(group)


def allowed_orientations(kind: str, dims: Tuple[float, float, float]) -> List[Tuple[float, float, float]]:
    l, w, h = dims
    if kind in {"fragile", "directional"}:
        return [(l, w, h)]
    perms = list(set(itertools.permutations((l, w, h))))
    perms.sort(key=lambda x: (x[2], -(x[0] * x[1]), -(x[0] + x[1])))
    return perms


def calc_layer_capacity(vt: str, group: str) -> Tuple[int, Tuple[float, float, float]]:
    vc = VEHICLE_TYPES[vt]
    L, W = vc["L"], vc["W"]
    good = get_good(group)
    kind = good["kind"]
    dims = good["dims"]

    best_count = 0
    best_orient = dims

    for a, b, c in allowed_orientations(kind, dims):
        nx = int(L // a)
        ny = int(W // b)
        count = nx * ny
        if count > best_count:
            best_count = count
            best_orient = (a, b, c)

    return best_count, best_orient


def place_layer(vehicle: VehicleLoad, group: str, start_z: float, max_height: float, remaining_qty: int) -> Tuple[int, float]:
    vc = VEHICLE_TYPES[vehicle.vehicle_type]
    good = get_good(group)
    weight = good["weight"]
    kind = good["kind"]

    layer_capacity, (a, b, c) = calc_layer_capacity(vehicle.vehicle_type, group)
    if start_z + c > max_height + EPS:
        return 0, start_z

    if kind == "fragile":
        max_layers = 1
    else:
        max_layers = min(MAX_LAYERS, int((max_height - start_z) // c))

    placed_total = 0
    current_z = start_z

    for _ in range(max_layers):
        nx = int(vc["L"] // a)
        ny = int(vc["W"] // b)
        layer_can = nx * ny
        if layer_can <= 0:
            break

        remain_weight_cap = vc["max_weight"] - vehicle.used_weight
        can_by_weight = int(remain_weight_cap // weight)
        take = min(layer_can, remaining_qty - placed_total, can_by_weight)
        if take <= 0:
            break

        placed = 0
        for iy in range(ny):
            for ix in range(nx):
                if placed >= take:
                    break
                vehicle.placements.append(
                    PlacementBox(
                        group=group,
                        x=ix * a,
                        y=iy * b,
                        z=current_z,
                        l=a,
                        w=b,
                        h=c
                    )
                )
                placed += 1
            if placed >= take:
                break

        placed_total += take
        vehicle.used_weight += take * weight
        vehicle.used_volume += take * a * b * c
        vehicle.group_counts[group] = vehicle.group_counts.get(group, 0) + take

        current_z += c

        if kind == "fragile":
            break

    return placed_total, current_z


def try_fill_vehicle(vehicle_id: str, vt: str, remaining: Dict[str, int], objective: str) -> VehicleLoad:
    vc = VEHICLE_TYPES[vt]
    vehicle = VehicleLoad(vehicle_id=vehicle_id, vehicle_type=vt, cost=vc["cost"])

    max_height = vc["H"] - TOP_CLEARANCE_CM
    current_z = 0.0

    if objective == "总车辆最少":
        groups_order = ["G4", "G5", "G3", "G1", "G2"]
    else:
        groups_order = ["G2", "G1", "G5", "G3", "G4"]

    while current_z < max_height - EPS:
        best_group = None
        best_gain = -1
        best_next_z = current_z
        best_count = 0

        for g in groups_order:
            if remaining[g] <= 0:
                continue

            temp_vehicle = VehicleLoad(vehicle_id="tmp", vehicle_type=vt, cost=vc["cost"])
            temp_vehicle.used_weight = vehicle.used_weight
            temp_vehicle.used_volume = vehicle.used_volume
            temp_vehicle.group_counts = dict(vehicle.group_counts)

            placed, next_z = place_layer(temp_vehicle, g, current_z, max_height, remaining[g])
            if placed <= 0:
                continue

            if objective == "总车辆最少":
                gain = placed
            else:
                gain = placed / vc["cost"]

            if gain > best_gain:
                best_gain = gain
                best_group = g
                best_next_z = next_z
                best_count = placed

        if best_group is None:
            break

        placed, next_z = place_layer(vehicle, best_group, current_z, max_height, remaining[best_group])
        if placed <= 0:
            break

        remaining[best_group] -= placed
        current_z = next_z

    return vehicle


def solve_mixed(objective: str) -> List[VehicleLoad]:
    fleet = []
    remaining = {g["group"]: g["qty"] for g in GOODS}
    vid = 1

    while sum(remaining.values()) > 0:
        candidates = []

        for vt in VEHICLE_TYPES:
            tmp = dict(remaining)
            veh = try_fill_vehicle(f"车{vid:03d}", vt, tmp, objective)

            if len(veh.placements) == 0:
                continue

            space_util = veh.used_volume / (
                VEHICLE_TYPES[vt]["L"] * VEHICLE_TYPES[vt]["W"] * (VEHICLE_TYPES[vt]["H"] - TOP_CLEARANCE_CM)
            )
            weight_util = veh.used_weight / VEHICLE_TYPES[vt]["max_weight"]

            if objective == "总车辆最少":
                score = (sum(veh.group_counts.values()), space_util, weight_util, -veh.cost)
            else:
                score = (veh.used_volume / max(veh.cost, EPS), sum(veh.group_counts.values()), space_util, weight_util)

            candidates.append((score, veh))

        if not candidates:
            raise RuntimeError("无法继续生成可行车辆方案")

        candidates.sort(key=lambda x: x[0], reverse=True)
        chosen = candidates[0][1]

        for g, cnt in chosen.group_counts.items():
            remaining[g] -= cnt

        fleet.append(chosen)
        vid += 1

        if vid > 50:
            break

    return fleet


def summary(fleet: List[VehicleLoad], objective: str):
    c = Counter(v.vehicle_type for v in fleet)
    total_vol = sum(v.used_volume for v in fleet)
    total_cap = sum(
        VEHICLE_TYPES[v.vehicle_type]["L"] *
        VEHICLE_TYPES[v.vehicle_type]["W"] *
        (VEHICLE_TYPES[v.vehicle_type]["H"] - TOP_CLEARANCE_CM)
        for v in fleet
    )
    return {
        "目标": objective,
        "总车辆数": len(fleet),
        "1型车辆数": c.get("车型1", 0),
        "2型车辆数": c.get("车型2", 0),
        "总成本": round(sum(v.cost for v in fleet), 2),
        "平均空间利用率": round(total_vol / max(total_cap, EPS), 6),
        "平均载重利用率": round(
            sum(v.used_weight / VEHICLE_TYPES[v.vehicle_type]["max_weight"] for v in fleet) / max(len(fleet), 1), 6
        ),
    }


def write_summary(fleet, objective):
    row = summary(fleet, objective)
    with open(out_path(f"{objective}_汇总.csv"), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(row.keys()))
        w.writeheader()
        w.writerow(row)


def write_vehicle_details(fleet, objective):
    with open(out_path(f"{objective}_车辆详情.csv"), "w", newline="", encoding="utf-8-sig") as f:
        fields = [
            "车辆编号", "车型", "货物总数", "车辆成本",
            "已用重量", "最大载重", "载重利用率",
            "已用体积", "总体积", "空间利用率"
        ]
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for v in fleet:
            vc = VEHICLE_TYPES[v.vehicle_type]
            total_cap = vc["L"] * vc["W"] * (vc["H"] - TOP_CLEARANCE_CM)
            w.writerow({
                "车辆编号": v.vehicle_id,
                "车型": v.vehicle_type,
                "货物总数": sum(v.group_counts.values()),
                "车辆成本": v.cost,
                "已用重量": round(v.used_weight, 4),
                "最大载重": vc["max_weight"],
                "载重利用率": round(v.used_weight / vc["max_weight"], 6),
                "已用体积": round(v.used_volume, 4),
                "总体积": round(total_cap, 4),
                "空间利用率": round(v.used_volume / total_cap, 6)
            })


def write_group_loads(fleet, objective):
    groups = [g["group"] for g in GOODS]
    with open(out_path(f"{objective}_各组装载.csv"), "w", newline="", encoding="utf-8-sig") as f:
        fields = ["车辆编号", "车型"] + groups
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for v in fleet:
            row = {"车辆编号": v.vehicle_id, "车型": v.vehicle_type}
            for g in groups:
                row[g] = v.group_counts.get(g, 0)
            w.writerow(row)


def write_comparison(sa, sb):
    with open(out_path("两目标对比表.csv"), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["指标", "总车辆最少", "总成本最低"])
        for k in ["总车辆数", "1型车辆数", "2型车辆数", "总成本", "平均空间利用率", "平均载重利用率"]:
            w.writerow([k, sa[k], sb[k]])


def check_solution(fleet: List[VehicleLoad], objective: str):
    required = {g["group"]: g["qty"] for g in GOODS}
    actual = Counter()
    errors = []

    for v in fleet:
        for g, cnt in v.group_counts.items():
            actual[g] += cnt
        if v.used_weight > VEHICLE_TYPES[v.vehicle_type]["max_weight"] + EPS:
            errors.append(f"{v.vehicle_id} 超载")

    for g in required:
        if actual[g] < required[g]:
            errors.append(f"{g} 缺货 {required[g] - actual[g]}")
        elif actual[g] > required[g]:
            errors.append(f"{g} 超装 {actual[g] - required[g]}")

    with open(out_path(f"{objective}_自动核对结果.txt"), "w", encoding="utf-8") as f:
        if errors:
            f.write("核对未通过：\n")
            for e in errors:
                f.write(e + "\n")
        else:
            f.write("核对通过：无缺货、无超装、无超载。\n")
    return errors


def cuboid_faces(x, y, z, dx, dy, dz):
    p = [
        (x, y, z), (x + dx, y, z), (x + dx, y + dy, z), (x, y + dy, z),
        (x, y, z + dz), (x + dx, y, z + dz), (x + dx, y + dy, z + dz), (x, y + dy, z + dz)
    ]
    return [
        [p[0], p[1], p[2], p[3]],
        [p[4], p[5], p[6], p[7]],
        [p[0], p[1], p[5], p[4]],
        [p[1], p[2], p[6], p[5]],
        [p[2], p[3], p[7], p[6]],
        [p[3], p[0], p[4], p[7]],
    ]


def visualize_vehicle(v: VehicleLoad, objective: str):
    vc = VEHICLE_TYPES[v.vehicle_type]
    L, W, H = vc["L"], vc["W"], vc["H"] - TOP_CLEARANCE_CM

    fig = plt.figure(figsize=(10, 7.6))
    ax = fig.add_subplot(111, projection="3d")

    shell = Poly3DCollection(
        cuboid_faces(0, 0, 0, L, W, H),
        facecolors=(0.82, 0.9, 1.0, 0.05),
        edgecolors="gray",
        linewidths=0.8
    )
    ax.add_collection3d(shell)

    for p in v.placements:
        poly = Poly3DCollection(
            cuboid_faces(p.x, p.y, p.z, p.l, p.w, p.h),
            facecolors=COLORS.get(p.group, "#999999"),
            edgecolors="black",
            linewidths=0.12,
            alpha=0.78
        )
        ax.add_collection3d(poly)

    legend_handles = [
        Patch(facecolor=COLORS[g], edgecolor="black", label=GROUP_LABELS[g])
        for g in ["G1", "G2", "G3", "G4", "G5"]
    ]
    ax.legend(handles=legend_handles, loc="upper left", bbox_to_anchor=(1.02, 1.0))

    total_cap = L * W * H
    ax.set_xlim(0, L)
    ax.set_ylim(0, W)
    ax.set_zlim(0, H)
    ax.set_xlabel("长度/cm")
    ax.set_ylabel("宽度/cm")
    ax.set_zlabel("高度/cm")
    ax.set_title(
        f"{objective} - {v.vehicle_id}（{v.vehicle_type}）\n"
        f"货物数={sum(v.group_counts.values())}，空间利用率={v.used_volume / total_cap:.3f}"
    )
    ax.view_init(elev=22, azim=-60)
    ax.set_box_aspect((L, W, H))
    plt.tight_layout()
    plt.savefig(out_path(f"三维装箱图_{objective}_{v.vehicle_id}.png"), dpi=220, bbox_inches="tight")
    plt.close(fig)


def print_summary(fleet, objective):
    s = summary(fleet, objective)
    print("=" * 72)
    print(f"目标：{objective}")
    for k, v in s.items():
        print(f"{k}: {v}")
    print("=" * 72)


def main():
    ensure_output_dir()
    t0 = time.time()

    print("正在求解：总车辆最少...")
    fleet_mv = solve_mixed("总车辆最少")

    print("正在求解：总成本最低...")
    fleet_mc = solve_mixed("总成本最低")

    write_summary(fleet_mv, "总车辆最少")
    write_summary(fleet_mc, "总成本最低")
    write_vehicle_details(fleet_mv, "总车辆最少")
    write_vehicle_details(fleet_mc, "总成本最低")
    write_group_loads(fleet_mv, "总车辆最少")
    write_group_loads(fleet_mc, "总成本最低")

    sa = summary(fleet_mv, "总车辆最少")
    sb = summary(fleet_mc, "总成本最低")
    write_comparison(sa, sb)

    err_mv = check_solution(fleet_mv, "总车辆最少")
    err_mc = check_solution(fleet_mc, "总成本最低")

    print("正在生成三维装箱图...")
    for v in fleet_mv:
        visualize_vehicle(v, "总车辆最少")
    for v in fleet_mc:
        visualize_vehicle(v, "总成本最低")

    print_summary(fleet_mv, "总车辆最少")
    print_summary(fleet_mc, "总成本最低")

    if not err_mv and not err_mc:
        print("自动核对通过：无缺货、无超装、无超载。")
    else:
        print("自动核对未通过，请查看输出文件。")

    print(f"总运行时间：{time.time() - t0:.2f} 秒")
    print(f"结果已输出到：{OUTPUT_DIR}")


if __name__ == "__main__":
    main()

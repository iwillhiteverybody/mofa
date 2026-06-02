import os
import math
import random
from dataclasses import dataclass, field
from collections import defaultdict
from itertools import permutations
from typing import List, Tuple, Dict, Optional

import pandas as pd
import matplotlib
import matplotlib.pyplot as plt
from matplotlib.patches import Patch
from mpl_toolkits.mplot3d.art3d import Poly3DCollection
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Border, Side, Alignment
from openpyxl.utils import get_column_letter

try:
    from tqdm.auto import tqdm
except Exception:
    tqdm = None

matplotlib.rcParams['font.sans-serif'] = ['Microsoft YaHei', 'SimHei', 'SimSun', 'Noto Sans CJK SC']
matplotlib.rcParams['axes.unicode_minus'] = False

SAFE_GAP_CM = 3.0
EPS = 1e-9
UNIT_CM = 5
DEFAULT_SEED = 20260419

# stable, no OR-Tools
MAX_HEIGHT_CHOICES = 6
MAX_PATTERN_DEPTH = 42
V1_MULTISTART = 10
V2_MULTISTART = 6
TAIL_GROUP_V1 = 6
TAIL_GROUP_V2 = 4
TAIL_REBUILD_ATTEMPTS_V1 = 16
TAIL_REBUILD_ATTEMPTS_V2 = 10


class ProgressBar:
    def __init__(self, total: int, desc: str):
        self.total = max(1, int(total))
        self.bar = tqdm(total=self.total, desc=desc, ncols=100) if tqdm else None
        if self.bar is None:
            print(f"[{desc}] 0/{self.total}")

    def update(self, n: int = 1):
        if self.bar is not None:
            self.bar.update(n)

    def close(self):
        if self.bar is not None:
            self.bar.close()


@dataclass(frozen=True)
class VehicleType:
    name: str
    L: int
    W: int
    H: int
    max_weight: float
    trip_cost: float

    @property
    def usable_height(self) -> int:
        return int(self.H - SAFE_GAP_CM)

    @property
    def volume_cm3(self) -> int:
        return self.L * self.W * self.usable_height


@dataclass(frozen=True)
class ItemType:
    code: str
    category: str
    l: int
    w: int
    h: int
    weight: float
    quantity: int

    @property
    def volume_cm3(self) -> int:
        return self.l * self.w * self.h

    @property
    def density(self) -> float:
        return self.weight / max(self.volume_cm3 / 1e6, EPS)

    @property
    def orientations(self) -> List[Tuple[int, int, int]]:
        if self.category == '定向件':
            return [(self.l, self.w, self.h)]
        return list(sorted(set(permutations((self.l, self.w, self.h), 3))))


@dataclass
class Placement:
    item_id: str
    code: str
    category: str
    x: int
    y: int
    z: int
    dx: int
    dy: int
    dz: int
    weight: float

    @property
    def volume_cm3(self) -> int:
        return self.dx * self.dy * self.dz


@dataclass(frozen=True)
class ColumnPattern:
    code: str
    category: str
    dx: int
    dy: int
    dz: int
    nz: int
    count: int
    total_weight: float
    total_volume_cm3: int
    density: float
    height_fill: float

    @property
    def x_units(self) -> int:
        return self.dx // UNIT_CM


@dataclass
class TruckPlan:
    vehicle: VehicleType
    truck_id: str
    placements: List[Placement] = field(default_factory=list)
    used_weight_kg: float = 0.0
    loaded_counts: Dict[str, int] = field(default_factory=dict)

    @property
    def used_volume_cm3(self) -> int:
        return sum(p.volume_cm3 for p in self.placements)

    @property
    def space_utilization(self) -> float:
        return self.used_volume_cm3 / max(self.vehicle.volume_cm3, 1)

    @property
    def weight_utilization(self) -> float:
        return self.used_weight_kg / max(self.vehicle.max_weight, 1.0)

    @property
    def objective(self) -> float:
        return 0.68 * self.space_utilization + 0.32 * self.weight_utilization


def build_items() -> Dict[str, ItemType]:
    return {
        'G1': ItemType('G1', '标准件', 60, 40, 30, 12, 800),
        'G2': ItemType('G2', '标准件', 50, 35, 25, 8, 1000),
        'G3': ItemType('G3', '易碎件', 70, 50, 40, 15, 300),
        'G4': ItemType('G4', '定向件', 80, 60, 50, 25, 400),
        'G5': ItemType('G5', '定向件', 40, 40, 60, 18, 500),
    }


def build_vehicles() -> Dict[str, VehicleType]:
    return {
        '车型1': VehicleType('车型1', 420, 210, 220, 6000, 450),
        '车型2': VehicleType('车型2', 680, 245, 250, 10000, 700),
    }


def preferred_nz_values(max_nz: int, fragile: bool) -> List[int]:
    if fragile:
        return [1]
    vals = {1, max_nz, max(1, max_nz - 1), max(1, max_nz - 2), max(1, (max_nz + 1) // 2),
            max(1, int(round(max_nz * 0.75)))}
    vals = sorted(v for v in vals if 1 <= v <= max_nz)
    return vals[-MAX_HEIGHT_CHOICES:]


def generate_column_patterns(vehicle: VehicleType, item_types: Dict[str, ItemType]) -> Dict[int, List[ColumnPattern]]:
    by_depth: Dict[int, List[ColumnPattern]] = defaultdict(list)
    for item in item_types.values():
        for dx, dy, dz in item.orientations:
            if dx > vehicle.L or dy > vehicle.W or dz > vehicle.usable_height:
                continue
            max_nz = vehicle.usable_height // dz
            for nz in preferred_nz_values(max_nz, item.category == '易碎件'):
                count = nz
                total_weight = item.weight * count
                total_volume = item.volume_cm3 * count
                by_depth[dy].append(
                    ColumnPattern(
                        code=item.code,
                        category=item.category,
                        dx=dx,
                        dy=dy,
                        dz=dz,
                        nz=nz,
                        count=count,
                        total_weight=total_weight,
                        total_volume_cm3=total_volume,
                        density=total_weight / max(total_volume / 1e6, EPS),
                        height_fill=(dz * nz) / max(vehicle.usable_height, 1),
                    )
                )
    return by_depth


def base_vehicle_modes(vehicle_name: str) -> List[Dict]:
    if vehicle_name == '车型1':
        return [
            {'name': 'V1_fill', 'depth_order': 'asc', 'vol_w': 0.62, 'wt_w': 0.14, 'hf_w': 0.16, 'den_w': 0.08,
             'mix_bonus': 0.04, 'fill_bonus': 0.36},
            {'name': 'V1_weight', 'depth_order': 'asc', 'vol_w': 0.54, 'wt_w': 0.24, 'hf_w': 0.12, 'den_w': 0.10,
             'mix_bonus': 0.04, 'fill_bonus': 0.32},
            {'name': 'V1_depth_desc', 'depth_order': 'desc', 'vol_w': 0.60, 'wt_w': 0.16, 'hf_w': 0.18, 'den_w': 0.06,
             'mix_bonus': 0.03, 'fill_bonus': 0.38},
            {'name': 'V1_middle', 'depth_order': 'middle', 'vol_w': 0.58, 'wt_w': 0.18, 'hf_w': 0.16, 'den_w': 0.08,
             'mix_bonus': 0.05, 'fill_bonus': 0.34},
            {'name': 'V1_pattern', 'depth_order': 'pattern', 'vol_w': 0.56, 'wt_w': 0.18, 'hf_w': 0.14, 'den_w': 0.12,
             'mix_bonus': 0.06, 'fill_bonus': 0.30},
        ]
    return [
        {'name': 'V2_fill', 'depth_order': 'asc', 'vol_w': 0.60, 'wt_w': 0.18, 'hf_w': 0.16, 'den_w': 0.06,
         'mix_bonus': 0.03, 'fill_bonus': 0.34},
        {'name': 'V2_desc', 'depth_order': 'desc', 'vol_w': 0.62, 'wt_w': 0.16, 'hf_w': 0.16, 'den_w': 0.06,
         'mix_bonus': 0.03, 'fill_bonus': 0.36},
        {'name': 'V2_balance', 'depth_order': 'middle', 'vol_w': 0.56, 'wt_w': 0.22, 'hf_w': 0.14, 'den_w': 0.08,
         'mix_bonus': 0.04, 'fill_bonus': 0.32},
    ]


def randomize_mode(mode: Dict, rng: random.Random) -> Dict:
    m = dict(mode)
    for k in ('vol_w', 'wt_w', 'hf_w', 'den_w', 'mix_bonus', 'fill_bonus'):
        m[k] = max(0.0, m[k] * (1.0 + rng.uniform(-0.12, 0.12)))
    if rng.random() < 0.35:
        m['depth_order'] = rng.choice(['asc', 'desc', 'middle', 'pattern'])
    m['name'] = mode['name'] + '_rnd'
    return m


def get_search_modes(vehicle_name: str, seed: int, target: Optional[int] = None) -> List[Dict]:
    rng = random.Random(seed)
    base = base_vehicle_modes(vehicle_name)
    if target is None:
        target = V1_MULTISTART if vehicle_name == '车型1' else V2_MULTISTART
    modes = list(base)
    while len(modes) < target:
        modes.append(randomize_mode(rng.choice(base), rng))
    return modes


def sort_depths(depths: List[int], mode: Dict) -> List[int]:
    uniq = sorted(set(depths))
    rule = mode['depth_order']
    if rule == 'asc':
        return sorted(uniq)
    if rule == 'desc':
        return sorted(uniq, reverse=True)
    if rule == 'middle':
        center = sum(uniq) / max(len(uniq), 1)
        return sorted(uniq, key=lambda x: abs(x - center))
    return sorted(uniq, key=lambda x: (x % 10 != 0, x))


def pattern_value(p: ColumnPattern, vehicle: VehicleType, mode: Dict) -> float:
    vol = p.total_volume_cm3 / vehicle.volume_cm3
    wt = p.total_weight / vehicle.max_weight
    den = min(1.0, p.density / 300.0)
    score = mode['vol_w'] * vol + mode['wt_w'] * wt + mode['hf_w'] * p.height_fill + mode['den_w'] * den
    if p.category == '易碎件':
        score -= 0.03
    if p.category == '定向件':
        score += 0.01
    return score


def build_best_shelf(vehicle: VehicleType, shelf_y: int, shelf_depth: int, remaining_counts: Dict[str, int],
                     current_weight: float, options: List[ColumnPattern], mode: Dict) -> Optional[Dict]:
    x_cap_units = vehicle.L // UNIT_CM
    weight_left = vehicle.max_weight - current_weight
    options = sorted(options, key=lambda p: pattern_value(p, vehicle, mode) / max(p.dx, 1), reverse=True)[
        :MAX_PATTERN_DEPTH]
    candidates = []

    for opt in options:
        max_repeat = min(remaining_counts.get(opt.code, 0) // opt.count, x_cap_units // opt.x_units)
        if max_repeat <= 0 or opt.total_weight > weight_left + EPS:
            continue
        k = 1
        r = max_repeat
        while r > 0:
            take = min(k, r)
            candidates.append({
                'pattern': opt,
                'mult': take,
                'x_units': opt.x_units * take,
                'score': pattern_value(opt, vehicle, mode) * take,
                'weight': opt.total_weight * take,
                'volume': opt.total_volume_cm3 * take,
                'count': opt.count * take,
            })
            r -= take
            k <<= 1

    if not candidates:
        return None

    dp = [None] * (x_cap_units + 1)
    dp[0] = {'score': 0.0, 'items': [], 'weight': 0.0, 'volume': 0, 'types': defaultdict(int)}

    for cand in candidates:
        w = cand['x_units']
        for x in range(x_cap_units, w - 1, -1):
            prev = dp[x - w]
            if prev is None:
                continue
            new_weight = prev['weight'] + cand['weight']
            if new_weight > weight_left + EPS:
                continue
            new_score = prev['score'] + cand['score'] + 0.001 * x
            if dp[x] is None or new_score > dp[x]['score']:
                types = defaultdict(int, prev['types'])
                types[cand['pattern'].code] += cand['count']
                dp[x] = {'score': new_score, 'items': prev['items'] + [cand], 'weight': new_weight,
                         'volume': prev['volume'] + cand['volume'], 'types': types}

    best_state = None
    best_eval = None
    for x, st in enumerate(dp):
        if st is None:
            continue
        fill = x / max(x_cap_units, 1)
        mix = len([k for k, v in st['types'].items() if v > 0])
        eval_score = st['score'] + mode['fill_bonus'] * fill + mode['mix_bonus'] * mix
        if best_eval is None or eval_score > best_eval:
            best_eval = eval_score
            best_state = st

    if best_state is None:
        return None

    placements = []
    used_counts = defaultdict(int)
    x_cursor = 0
    for ins in best_state['items']:
        patt = ins['pattern']
        for _ in range(ins['mult']):
            if x_cursor + patt.dx > vehicle.L + EPS:
                break
            placements.append({
                'code': patt.code,
                'category': patt.category,
                'x': x_cursor,
                'y': shelf_y,
                'dx': patt.dx,
                'dy': patt.dy,
                'dz': patt.dz,
                'nz': patt.nz,
                'count': patt.count,
                'total_weight': patt.total_weight,
                'total_volume_cm3': patt.total_volume_cm3,
            })
            used_counts[patt.code] += patt.count
            x_cursor += patt.dx

    if not placements:
        return None

    return {
        'depth': shelf_depth,
        'placements': placements,
        'used_counts': dict(used_counts),
        'weight': sum(p['total_weight'] for p in placements),
        'volume': sum(p['total_volume_cm3'] for p in placements),
        'score': best_eval,
    }


def choose_next_shelf(vehicle: VehicleType, y_cursor: int, remaining_counts: Dict[str, int], current_weight: float,
                      patterns_by_depth: Dict[int, List[ColumnPattern]], mode: Dict) -> Optional[Dict]:
    best = None
    for depth in sort_depths(list(patterns_by_depth.keys()), mode):
        if y_cursor + depth > vehicle.W + EPS:
            continue
        shelf = build_best_shelf(vehicle, y_cursor, depth, remaining_counts, current_weight, patterns_by_depth[depth],
                                 mode)
        if shelf is None:
            continue
        score = shelf['score'] + 0.12 * (shelf['volume'] / vehicle.volume_cm3) + 0.10 * (
                    shelf['weight'] / vehicle.max_weight)
        if best is None or score > best['score2']:
            best = {'score2': score, 'shelf': shelf}
    return None if best is None else best['shelf']


def expand_shelf_to_items(shelf: Dict, item_types: Dict[str, ItemType], vehicle_name: str, truck_idx: int,
                          seq_start: int) -> Tuple[List[Placement], int, Dict[str, int]]:
    placements = []
    seq = seq_start
    counts = defaultdict(int)
    for col in shelf['placements']:
        for k in range(col['nz']):
            placements.append(
                Placement(
                    item_id=f'{vehicle_name}_{truck_idx:03d}_{seq:05d}',
                    code=col['code'],
                    category=col['category'],
                    x=col['x'],
                    y=col['y'],
                    z=k * col['dz'],
                    dx=col['dx'],
                    dy=col['dy'],
                    dz=col['dz'],
                    weight=item_types[col['code']].weight,
                )
            )
            counts[col['code']] += 1
            seq += 1
    return placements, seq, dict(counts)


def build_one_truck(vehicle: VehicleType, item_types: Dict[str, ItemType],
                    patterns_by_depth: Dict[int, List[ColumnPattern]], remaining_counts: Dict[str, int], truck_idx: int,
                    mode: Dict) -> Optional[TruckPlan]:
    if sum(remaining_counts.values()) <= 0:
        return None

    truck = TruckPlan(vehicle=vehicle, truck_id=f'{vehicle.name}_{truck_idx:03d}')
    y_cursor = 0
    seq = 1
    min_depth = min(patterns_by_depth.keys())
    loaded_counts = defaultdict(int)

    while True:
        shelf = choose_next_shelf(vehicle, y_cursor, remaining_counts, truck.used_weight_kg, patterns_by_depth, mode)
        if shelf is None:
            break
        items, seq, shelf_counts = expand_shelf_to_items(shelf, item_types, vehicle.name, truck_idx, seq)
        truck.placements.extend(items)
        truck.used_weight_kg += shelf['weight']
        for code, cnt in shelf['used_counts'].items():
            remaining_counts[code] -= cnt
        for code, cnt in shelf_counts.items():
            loaded_counts[code] += cnt
        y_cursor += shelf['depth']
        if y_cursor >= vehicle.W - min_depth:
            break
        if truck.used_weight_kg >= vehicle.max_weight - EPS:
            break

    if not truck.placements:
        return None
    truck.loaded_counts = dict(loaded_counts)
    return truck


def build_fleet_with_mode(vehicle: VehicleType, item_types: Dict[str, ItemType],
                          patterns_by_depth: Dict[int, List[ColumnPattern]], mode: Dict,
                          counts_override: Optional[Dict[str, int]] = None, truck_id_offset: int = 1) -> List[
    TruckPlan]:
    remaining = {k: v.quantity for k, v in item_types.items()} if counts_override is None else dict(counts_override)
    fleet = []
    idx = truck_id_offset
    while sum(remaining.values()) > 0:
        truck = build_one_truck(vehicle, item_types, patterns_by_depth, remaining, idx, mode)
        if truck is None:
            return []
        fleet.append(truck)
        idx += 1
        if idx - truck_id_offset > 100:
            return []
    return fleet


def fleet_score(fleet: List[TruckPlan]) -> float:
    if not fleet:
        return -1e18
    avg_v = sum(t.space_utilization for t in fleet) / len(fleet)
    avg_w = sum(t.weight_utilization for t in fleet) / len(fleet)
    return -1000.0 * len(fleet) + 260.0 * avg_v + 140.0 * avg_w


def aggregate_counts_from_trucks(trucks: List[TruckPlan]) -> Dict[str, int]:
    counts = defaultdict(int)
    for t in trucks:
        for c, v in t.loaded_counts.items():
            counts[c] += v
    return dict(counts)


def greedy_tail_rebuild(vehicle: VehicleType, item_types: Dict[str, ItemType],
                        patterns_by_depth: Dict[int, List[ColumnPattern]], tail_trucks: List[TruckPlan], seed: int) -> \
Optional[List[TruckPlan]]:
    counts = aggregate_counts_from_trucks(tail_trucks)
    attempts = TAIL_REBUILD_ATTEMPTS_V1 if vehicle.name == '车型1' else TAIL_REBUILD_ATTEMPTS_V2
    modes = get_search_modes(vehicle.name, seed, attempts)
    best = None
    for i, mode in enumerate(modes):
        rebuilt = build_fleet_with_mode(vehicle, item_types, patterns_by_depth, mode, counts_override=counts,
                                        truck_id_offset=1)
        if rebuilt and len(rebuilt) < len(tail_trucks):
            if best is None or fleet_score(rebuilt) > fleet_score(best):
                best = rebuilt
    return best


def deep_tail_search(vehicle: VehicleType, item_types: Dict[str, ItemType],
                     patterns_by_depth: Dict[int, List[ColumnPattern]], fleet: List[TruckPlan], seed: int) -> List[
    TruckPlan]:
    improved = True
    tail_group = TAIL_GROUP_V1 if vehicle.name == '车型1' else TAIL_GROUP_V2
    step = 0
    while improved:
        improved = False
        fleet.sort(key=lambda t: (t.objective, t.space_utilization, t.weight_utilization))
        max_g = min(tail_group, len(fleet))
        for g in range(max_g, 1, -1):
            chosen = fleet[:g]
            rebuilt = greedy_tail_rebuild(vehicle, item_types, patterns_by_depth, chosen, seed + step * 100 + g)
            if rebuilt is not None and len(rebuilt) < len(chosen):
                fleet = fleet[g:] + rebuilt
                improved = True
                break
        step += 1
    return fleet


def solve_fleet_for_vehicle(vehicle: VehicleType, item_types: Dict[str, ItemType], seed: int = DEFAULT_SEED) -> List[
    TruckPlan]:
    patterns_by_depth = generate_column_patterns(vehicle, item_types)
    modes = get_search_modes(vehicle.name, seed, V1_MULTISTART if vehicle.name == '车型1' else V2_MULTISTART)

    best_fleet = None
    best_mode_name = None
    bar = ProgressBar(len(modes), f'{vehicle.name}-稳定求解中')
    for mode in modes:
        fleet = build_fleet_with_mode(vehicle, item_types, patterns_by_depth, mode)
        if not fleet:
            bar.update(1)
            continue
        fleet = deep_tail_search(vehicle, item_types, patterns_by_depth, fleet, seed)
        if best_fleet is None or fleet_score(fleet) > fleet_score(best_fleet):
            best_fleet = fleet
            best_mode_name = mode['name']
        bar.update(1)
    bar.close()

    print(f'[{vehicle.name}] 最优策略={best_mode_name}, 车辆数={len(best_fleet)}')
    return best_fleet


def placements_to_dataframe(truck: TruckPlan, vehicle_name: str, vehicle_index: int = 1) -> pd.DataFrame:
    rows = []
    for i, p in enumerate(truck.placements, start=1):
        rows.append({
            '车型': vehicle_name,
            '车辆序号': vehicle_index,
            '货物序号': i,
            '货物ID': p.item_id,
            '货物编码': p.code,
            '货物类型': p.category,
            'X坐标(cm)': p.x,
            'Y坐标(cm)': p.y,
            'Z坐标(cm)': p.z,
            '长(cm)': p.dx,
            '宽(cm)': p.dy,
            '高(cm)': p.dz,
            '重量(kg)': p.weight,
        })
    return pd.DataFrame(rows)


def fleet_vehicle_summary_dataframe(fleet: List[TruckPlan], vehicle: VehicleType) -> pd.DataFrame:
    rows = []
    for i, truck in enumerate(fleet, start=1):
        rows.append({
            '车型': vehicle.name,
            '车辆序号': i,
            '装载件数': len(truck.placements),
            '空间利用率': truck.space_utilization,
            '载重利用率': truck.weight_utilization,
            '已装重量(kg)': truck.used_weight_kg,
            '已装体积(m³)': truck.used_volume_cm3 / 1e6,
            '单趟成本(元)': vehicle.trip_cost,
        })
    df = pd.DataFrame(rows)
    if not df.empty:
        total = {
            '车型': vehicle.name,
            '车辆序号': '合计/均值',
            '装载件数': df['装载件数'].sum(),
            '空间利用率': df['空间利用率'].mean(),
            '载重利用率': df['载重利用率'].mean(),
            '已装重量(kg)': df['已装重量(kg)'].sum(),
            '已装体积(m³)': df['已装体积(m³)'].sum(),
            '单趟成本(元)': df['单趟成本(元)'].sum(),
        }
        df = pd.concat([df, pd.DataFrame([total])], ignore_index=True)
    return df


def make_fleet_summary(fleet_results: Dict[str, Dict[str, object]]) -> pd.DataFrame:
    rows = []
    for vname, result in fleet_results.items():
        fleet = result['fleet']
        vehicle = result['vehicle']
        rows.append({
            '车型': vname,
            '使用车辆数': len(fleet),
            '平均空间利用率': sum(t.space_utilization for t in fleet) / len(fleet),
            '平均载重利用率': sum(t.weight_utilization for t in fleet) / len(fleet),
            '总运输成本(元)': len(fleet) * vehicle.trip_cost,
        })
    return pd.DataFrame(rows)


def make_truck_detail(fleet_results: Dict[str, Dict[str, object]]) -> pd.DataFrame:
    rows = []
    for vname, result in fleet_results.items():
        fleet = result['fleet']
        for idx, truck in enumerate(fleet, start=1):
            rows.append({
                '车型': vname,
                '车次': idx,
                '装入件数': len(truck.placements),
                '空间利用率': truck.space_utilization,
                '载重利用率': truck.weight_utilization,
                '已装体积(m³)': truck.used_volume_cm3 / 1e6,
                '已装重量(kg)': truck.used_weight_kg,
            })
    return pd.DataFrame(rows)


def draw_box(ax, x, y, z, dx, dy, dz, facecolor, alpha=0.62, edgecolor='k', linewidth=0.35):
    v = [
        (x, y, z), (x + dx, y, z), (x + dx, y + dy, z), (x, y + dy, z),
        (x, y, z + dz), (x + dx, y, z + dz), (x + dx, y + dy, z + dz), (x, y + dy, z + dz),
    ]
    faces = [
        [v[0], v[1], v[2], v[3]], [v[4], v[5], v[6], v[7]],
        [v[0], v[1], v[5], v[4]], [v[1], v[2], v[6], v[5]],
        [v[2], v[3], v[7], v[6]], [v[3], v[0], v[4], v[7]],
    ]
    poly = Poly3DCollection(faces, facecolors=facecolor, edgecolors=edgecolor, linewidths=linewidth, alpha=alpha)
    ax.add_collection3d(poly)


def visualize_vehicle(truck: TruckPlan, out_png: str, title: str):
    color_map = {'G1': '#4C78A8', 'G2': '#F58518', 'G3': '#E45756', 'G4': '#72B7B2', 'G5': '#54A24B'}
    fig = plt.figure(figsize=(12, 9))
    ax = fig.add_subplot(111, projection='3d')
    for p in truck.placements:
        draw_box(ax, p.x, p.y, p.z, p.dx, p.dy, p.dz, color_map.get(p.code, '#999999'))
    ax.set_xlim(0, truck.vehicle.L)
    ax.set_ylim(0, truck.vehicle.W)
    ax.set_zlim(0, truck.vehicle.usable_height)
    ax.set_xlabel('X 轴 / 厘米')
    ax.set_ylabel('Y 轴 / 厘米')
    ax.set_zlabel('Z 轴 / 厘米')
    ax.set_title(title)
    try:
        ax.set_box_aspect((truck.vehicle.L, truck.vehicle.W, truck.vehicle.usable_height))
    except Exception:
        pass
    ax.legend(handles=[Patch(facecolor=color_map[k], edgecolor='k', label=k) for k in color_map], loc='upper right',
              title='货物类型')
    plt.tight_layout()
    plt.savefig(out_png, dpi=220)
    plt.close(fig)


def plot_compare(table: pd.DataFrame, out_png: str):
    fig, ax = plt.subplots(figsize=(9, 5.5))
    labels = list(table['车型'])
    x = list(range(len(labels)))
    width = 0.22
    fa = table['平均空间利用率'].tolist()
    fw = table['平均载重利用率'].tolist()
    cost = [v / max(table['总运输成本(元)']) for v in table['总运输成本(元)'].tolist()]
    ax.bar([i - width for i in x], fa, width, label='平均空间利用率')
    ax.bar(x, fw, width, label='平均载重利用率')
    ax.bar([i + width for i in x], cost, width, label='归一化总运输成本')
    ax.set_xticks(x)
    ax.set_xticklabels(labels)
    ax.set_ylim(0, 1.05)
    ax.set_ylabel('利用率 / 成本比值')
    ax.set_title('车型方案对比图')
    ax.legend()
    ax.grid(axis='y', linestyle='--', alpha=0.35)
    plt.tight_layout()
    plt.savefig(out_png, dpi=220)
    plt.close(fig)


def _style_workbook(ws):
    header_fill = PatternFill('solid', fgColor='1F4E78')
    thin_gray = Side(style='thin', color='B7B7B7')
    border = Border(left=thin_gray, right=thin_gray, top=thin_gray, bottom=thin_gray)
    for cell in ws[1]:
        cell.font = Font(color='FFFFFF', bold=True)
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal='center', vertical='center')
        cell.border = border
    for row in ws.iter_rows(min_row=2):
        for cell in row:
            cell.border = border
            cell.alignment = Alignment(horizontal='right' if isinstance(cell.value, (int, float)) else 'center',
                                       vertical='center')
    for col in ws.columns:
        max_len = max(len(str(c.value)) if c.value is not None else 0 for c in col)
        ws.column_dimensions[get_column_letter(col[0].column)].width = min(max(12, max_len + 2), 28)
    ws.freeze_panes = 'A2'


def save_excel(output_path: str, summary: pd.DataFrame, detail: pd.DataFrame, detail_sheets: Dict[str, pd.DataFrame]):
    wb = Workbook()

    ws1 = wb.active
    ws1.title = '车辆批次汇总'
    for row in [summary.columns.tolist()] + summary.values.tolist():
        ws1.append(list(row))
    _style_workbook(ws1)
    for c in ['C', 'D']:
        for row in range(2, ws1.max_row + 1):
            ws1[f'{c}{row}'].number_format = '0.0%'

    ws2 = wb.create_sheet('车次明细')
    for row in [detail.columns.tolist()] + detail.values.tolist():
        ws2.append(list(row))
    _style_workbook(ws2)
    for c in ['D', 'E']:
        for row in range(2, ws2.max_row + 1):
            ws2[f'{c}{row}'].number_format = '0.0%'

    for sheet_name, df in detail_sheets.items():
        wsx = wb.create_sheet(sheet_name[:31])
        for row in [df.columns.tolist()] + df.values.tolist():
            wsx.append(list(row))
        _style_workbook(wsx)

    wb.save(output_path)


def run_problem1(output_dir: str = '问题一计算结果', export_visuals: bool = True, seed: int = DEFAULT_SEED):
    os.makedirs(output_dir, exist_ok=True)
    item_types = build_items()
    vehicles = build_vehicles()

    fleet_results = {}
    detail_sheets = {}

    for vname, vehicle in vehicles.items():
        fleet = solve_fleet_for_vehicle(vehicle, item_types, seed=seed)
        fleet_results[vname] = {'fleet': fleet, 'vehicle': vehicle}

        frames = []
        vis_bar = ProgressBar(len(fleet), f'{vname}-可视化导出中')
        for i, truck in enumerate(fleet, start=1):
            df = placements_to_dataframe(truck, vname, i)
            frames.append(df)
            if export_visuals:
                visualize_vehicle(truck, os.path.join(output_dir, f'{vname}第{i}辆车三维装箱图.png'),
                                  f'{vname} 第{i}辆车三维装箱示意图')
            vis_bar.update(1)
        vis_bar.close()

        fleet_detail = pd.concat(frames, ignore_index=True)
        detail_sheets[f'{vname}_全批次详单'] = fleet_detail
        fleet_detail.to_csv(os.path.join(output_dir, f'{vname}车队全量装箱明细.csv'), index=False, encoding='utf-8-sig')
        fleet_vehicle_summary_dataframe(fleet, vehicle).to_csv(os.path.join(output_dir, f'{vname}车队汇总表.csv'),
                                                               index=False, encoding='utf-8-sig')

    # 生成汇总文件（无表5表6，纯名称）
    summary_df = make_fleet_summary(fleet_results)
    detail_df = make_truck_detail(fleet_results)

    summary_df.to_csv(os.path.join(output_dir, '车辆批次汇总.csv'), index=False, encoding='utf-8-sig')
    detail_df.to_csv(os.path.join(output_dir, '车次明细.csv'), index=False, encoding='utf-8-sig')

    if export_visuals:
        plot_compare(summary_df, os.path.join(output_dir, '车型方案对比图.png'))

    save_excel(os.path.join(output_dir, '问题一装箱方案汇总表.xlsx'), summary_df, detail_df, detail_sheets)

    print(f'计算完成，所有结果已保存至文件夹：{output_dir}')


if __name__ == '__main__':
    run_problem1(output_dir='问题一计算结果', export_visuals=True, seed=DEFAULT_SEED)
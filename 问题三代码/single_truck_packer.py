import numpy as np

class PlacedItem:
    def __init__(self, good, x, y, z, posture, orientation):
        self.good = good
        self.x, self.y, self.z = x, y, z
        self.posture = posture
        self.orientation = orientation

class TruckPacker:
    def __init__(self, truck, params):
        self.truck = truck
        self.length = truck['length']
        self.width = truck['width']
        self.height = truck['height']
        self.max_weight = truck['max_weight']
        self.items = []
        self.current_weight = 0
        self.params = params
        self._max_attempts_per_cycle = 800   # 每个放置周期的最大尝试次数
        self._k_candidates = 100             # 每次只尝试前K个优先级最高的货物

    def _get_postures(self, good):
        if good['directional']:
            return [0]
        if good['fragile']:
            return [0]
        return list(range(6))

    def _get_dimensions(self, good, posture):
        dims = [
            (good['l'], good['w'], good['h']),
            (good['l'], good['h'], good['w']),
            (good['w'], good['l'], good['h']),
            (good['w'], good['h'], good['l']),
            (good['h'], good['l'], good['w']),
            (good['h'], good['w'], good['l'])
        ]
        return dims[posture]

    def _is_feasible(self, x, y, z, l, w, h, good):
        # 1. 边界
        if x + l > self.length or y + w > self.width or z + h > self.height - self.params['delta']:
            return False
        # 2. 非重叠
        for item in self.items:
            ix, iy, iz = item.x, item.y, item.z
            il, iw, ih = item.orientation
            if not (x + l <= ix or ix + il <= x or y + w <= iy or iy + iw <= y or z + h <= iz or iz + ih <= z):
                return False
        # 3. 支撑稳定性（仅非底层）
        if z > 0:
            support_area = 0.0
            for item in self.items:
                if abs(item.z + item.orientation[2] - z) < 1e-3:
                    overlap = max(0, min(x + l, item.x + item.orientation[0]) - max(x, item.x)) * \
                              max(0, min(y + w, item.y + item.orientation[1]) - max(y, item.y))
                    support_area += overlap
            if support_area / (l * w) < self.params.get('rho0', 0.8):
                return False
        # 4. 承重
        if good['m'] / (l * w) > self.params.get('p_max', 500):
            return False
        # 5. 特殊规则
        if good['fragile'] and z > 0:
            return False
        return True

    def _generate_extreme_points(self):
        points = set([(0.0, 0.0, 0.0)])
        for item in self.items:
            x, y, z = item.x, item.y, item.z
            l, w, h = item.orientation
            points.add((x + l, y, z))
            points.add((x, y + w, z))
            points.add((x, y, z + h))
        point_list = list(points)
        return sorted(point_list, key=lambda p: (p[2], p[1], p[0]))[:100]  # 限制候选点数量加速

    def _calculate_score(self, x, y, z, l, w, h, good):
        fill = (l * w * h) / (self.length * self.width * self.height)
        stable = 1.0
        low = 1 - z / self.height
        compact = 1 / (x + y + 1)
        return 0.3 * fill + 0.3 * stable + 0.2 * low + 0.2 * compact

    def pack(self, goods):
        if not goods:
            return [], 0
        # 优先级排序
        sorted_goods = sorted(goods, key=lambda g: g['volume']*0.4 + g['m']*0.4 + (1 if g.get('fragile', False) else 0)*0.2, reverse=True)
        remaining = sorted_goods[:]
        while remaining:
            best_score, best_place = -np.inf, None
            candidates = self._generate_extreme_points()
            candidates_goods = remaining[:self._k_candidates]
            local_attempts = 0
            for good in candidates_goods:
                for posture in self._get_postures(good):
                    l, w, h = self._get_dimensions(good, posture)
                    for cx, cy, cz in candidates:
                        local_attempts += 1
                        if local_attempts > self._max_attempts_per_cycle:
                            break
                        if self._is_feasible(cx, cy, cz, l, w, h, good):
                            score = self._calculate_score(cx, cy, cz, l, w, h, good)
                            if score > best_score:
                                best_score = score
                                best_place = (good, cx, cy, cz, posture, l, w, h)
                    if local_attempts > self._max_attempts_per_cycle:
                        break
                if local_attempts > self._max_attempts_per_cycle:
                    break
            if best_place:
                good, x, y, z, posture, l, w, h = best_place
                self.items.append(PlacedItem(good, x, y, z, posture, (l, w, h)))
                self.current_weight += good['m']
                remaining.remove(good)
            else:
                break  # 当前车无法继续放置，结束本车
        return self.items, self.current_weight

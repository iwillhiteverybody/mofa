import numpy as np
from single_truck_packer import TruckPacker


def multi_truck_optimize(goods, trucks, target='min_vehicles', params=None):
    if params is None:
        params = {'lambda': 0.5, 'rho0': 0.8, 'p_max': 500, 'delta': 3}

    vehicle_list = []
    remaining = goods[:]
    while remaining:
        best_truck = None
        best_items = None
        best_cost_benefit = -np.inf
        for truck in trucks:
            packer = TruckPacker(truck, params)
            items, weight = packer.pack(remaining)
            if items:
                used_vol = sum(i.orientation[0] * i.orientation[1] * i.orientation[2] for i in items)
                benefit = used_vol / truck['cost'] if target == 'min_cost' else len(items)
                if benefit > best_cost_benefit:
                    best_cost_benefit = benefit
                    best_truck = truck
                    best_items = items
        if best_items:
            vehicle_list.append({'truck': best_truck, 'items': best_items})
            placed_ids = {item.good['id'] for item in best_items}
            remaining = [g for g in remaining if g['id'] not in placed_ids]
        else:
            break
    return vehicle_list

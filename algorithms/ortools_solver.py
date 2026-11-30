"""OR-Tools로 합승 경로를 찾아 다른 계산 결과와 비교합니다."""

from __future__ import annotations

import math

from algorithms.route_optimizer import RouteProblem
from models.route import RoutePlan, VisitEvent


def ortools_route(problem: RouteProblem, time_limit_seconds: int = 2) -> RoutePlan | None:
    """한 합승 그룹의 승차 순서, 탑승 인원, 우회 시간을 지키는 경로를 찾습니다."""
    try:
        from ortools.constraint_solver import pywrapcp, routing_enums_pb2
    except ImportError as exc:  # pragma: no cover - exercised only in incomplete installs
        raise RuntimeError("OR-Tools is not installed; install the requirements.txt dependencies") from exc

    best: RoutePlan | None = None
    passenger_by_id = problem.passenger_by_id

    for start_id, anchor in passenger_by_id.items():
        # 택시는 기준 승객의 출발지에서 시작하고, 기준 승객은 이미 탑승한 상태입니다.
        # 따라서 기준 승객은 하차 지점만 경로에 추가합니다.
        node_specs: list[tuple[str, str, str]] = [("start", start_id, "start")]
        node_specs.append(("event", start_id, "dropoff"))
        for passenger in problem.passengers:
            if passenger.passenger_id == start_id:
                continue
            node_specs.append(("event", passenger.passenger_id, "pickup"))
            node_specs.append(("event", passenger.passenger_id, "dropoff"))
        end_node = len(node_specs)
        node_specs.append(("end", start_id, "dropoff"))

        def location_id(node: int) -> str:
            if node == end_node:
                raise ValueError("the dummy end node has no geographic location")
            _, pid, kind = node_specs[node]
            if kind in {"start", "pickup"}:
                return passenger_by_id[pid].pickup.location_id
            return passenger_by_id[pid].dropoff.location_id

        manager = pywrapcp.RoutingIndexManager(len(node_specs), 1, [0], [end_node])
        routing = pywrapcp.RoutingModel(manager)

        def distance_callback(from_index: int, to_index: int) -> int:
            if manager.IndexToNode(to_index) == end_node:
                return 0
            origin = location_id(manager.IndexToNode(from_index))
            destination = location_id(manager.IndexToNode(to_index))
            leg = problem.legs.get((origin, destination))
            return int(round(leg.distance_km * 1000)) if leg else 10**12

        def time_callback(from_index: int, to_index: int) -> int:
            if manager.IndexToNode(to_index) == end_node:
                return 0
            origin = location_id(manager.IndexToNode(from_index))
            destination = location_id(manager.IndexToNode(to_index))
            leg = problem.legs.get((origin, destination))
            return int(round(leg.duration_min * 60)) if leg else 10**12

        def demand_callback(index: int) -> int:
            node = manager.IndexToNode(index)
            if node == 0:
                return 1  # the anchor passenger is onboard as the taxi departs
            if node == end_node:
                return 0
            kind = node_specs[node][2]
            if kind == "pickup":
                return 1
            if kind == "dropoff":
                return -1
            return 0

        distance_index = routing.RegisterTransitCallback(distance_callback)
        time_index = routing.RegisterTransitCallback(time_callback)
        demand_index = routing.RegisterUnaryTransitCallback(demand_callback)
        routing.SetArcCostEvaluatorOfAllVehicles(distance_index)
        routing.AddDimension(time_index, 0, 24 * 60 * 60, True, "Time")
        time_dimension = routing.GetDimensionOrDie("Time")
        routing.AddDimensionWithVehicleCapacity(
            demand_index,
            0,
            [problem.max_capacity],
            True,
            "Capacity",
        )

        pickup_nodes: dict[str, int] = {}
        dropoff_nodes: dict[str, int] = {}
        for node, (_, pid, kind) in enumerate(node_specs):
            if node == 0 or node == end_node:
                continue
            if kind == "pickup":
                pickup_nodes[pid] = node
            else:
                dropoff_nodes[pid] = node

        solver = routing.solver()
        for passenger in problem.passengers:
            dropoff_index = manager.NodeToIndex(dropoff_nodes[passenger.passenger_id])
            max_ride_seconds = math.ceil(
                (problem.solo_times_min[passenger.passenger_id] + passenger.max_detour_min) * 60
            )
            if passenger.passenger_id == start_id:
                # 기준 승객의 이동 시간은 택시가 출발할 때부터 계산합니다.
                solver.Add(time_dimension.CumulVar(dropoff_index) <= max_ride_seconds)
            else:
                pickup_index = manager.NodeToIndex(pickup_nodes[passenger.passenger_id])
                routing.AddPickupAndDelivery(pickup_index, dropoff_index)
                solver.Add(routing.VehicleVar(pickup_index) == routing.VehicleVar(dropoff_index))
                solver.Add(time_dimension.CumulVar(pickup_index) <= time_dimension.CumulVar(dropoff_index))
                solver.Add(
                    time_dimension.CumulVar(dropoff_index)
                    <= time_dimension.CumulVar(pickup_index) + max_ride_seconds
                )

        search = pywrapcp.DefaultRoutingSearchParameters()
        search.first_solution_strategy = routing_enums_pb2.FirstSolutionStrategy.PATH_CHEAPEST_ARC
        search.local_search_metaheuristic = routing_enums_pb2.LocalSearchMetaheuristic.GUIDED_LOCAL_SEARCH
        search.time_limit.seconds = max(1, int(time_limit_seconds))
        assignment = routing.SolveWithParameters(search)
        if assignment is None:
            continue

        sequence: list[VisitEvent] = []
        index = routing.Start(0)
        while not routing.IsEnd(index):
            node = manager.IndexToNode(index)
            if node != 0:
                _, pid, kind = node_specs[node]
                sequence.append(VisitEvent(kind, pid))
            index = assignment.Value(routing.NextVar(index))

        try:
            plan = problem.evaluate_sequence(sequence, start_id)
        except (KeyError, ValueError):
            # 연결되지 않은 도로 구간은 큰 비용으로 표시합니다.
            # 그래도 그런 구간이 포함된 결과는 사용하지 않습니다.
            continue
        if plan.feasible and (
            best is None
            or (plan.total_distance_km, plan.total_duration_min)
            < (best.total_distance_km, best.total_duration_min)
        ):
            best = plan

    return best

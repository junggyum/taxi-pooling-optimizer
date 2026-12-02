import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import networkx as nx
from shapely.geometry import box

from algorithms.greedy import greedy_route
from algorithms.route_optimizer import exact_route
from services.routing_service import MapDataError, RoadRouter
from tests.helpers import two_passenger_problem


class RoutingTests(unittest.TestCase):
    def test_exact_route_respects_pickup_precedence_and_is_feasible(self):
        problem = two_passenger_problem()
        plan = exact_route(problem)

        self.assertIsNotNone(plan)
        self.assertTrue(plan.feasible)
        self.assertLessEqual(plan.total_distance_km, 7.0)
        positions = {
            (event.kind, event.passenger_id): index
            for index, event in enumerate(plan.events)
        }
        for passenger in problem.passengers:
            self.assertLess(
                positions[("pickup", passenger.passenger_id)],
                positions[("dropoff", passenger.passenger_id)],
            )

    def test_greedy_returns_a_constraint_valid_route(self):
        plan = greedy_route(two_passenger_problem())
        self.assertIsNotNone(plan)
        self.assertTrue(plan.feasible)
        self.assertEqual(set(plan.detour_minutes), {"A", "B"})

    def test_coordinates_outside_nowon_are_rejected(self):
        router = self._make_router()
        with self.assertRaisesRegex(ValueError, "서울 노원구 안"):
            router.location_from_coordinates("outside", "목적지", 37.65, 127.11)

    def test_single_node_road_path_returns_zero_length_leg(self):
        router = self._make_router()
        leg = router._make_leg_from_path([1])
        self.assertEqual(leg.distance_km, 0.0)
        self.assertEqual(leg.duration_min, 0.0)
        self.assertEqual(leg.geometry, ((37.65, 127.05),))

    def test_addresses_outside_nowon_are_rejected(self):
        router = self._make_router()
        with patch("services.routing_service.ox.geocode", return_value=(37.65, 127.11)):
            with self.assertRaisesRegex(ValueError, "서울 노원구 안"):
                router.geocode_address("노원구 밖 주소", "outside", "목적지")

    def test_map_download_error_keeps_the_original_reason(self):
        with TemporaryDirectory() as temporary_directory:
            cache_dir = Path(temporary_directory) / "http"
            graph_path = Path(temporary_directory) / "nowon.graphml"
            with (
                patch("services.routing_service.OSM_CACHE_DIR", cache_dir),
                patch("services.routing_service.ox.settings.cache_folder", str(cache_dir)),
                patch.object(RoadRouter, "_load_boundary", return_value=box(127.0, 37.6, 127.1, 37.7)),
                patch("services.routing_service.ox.graph_from_place", side_effect=OSError("test network offline")),
            ):
                with self.assertRaisesRegex(MapDataError, "test network offline") as error:
                    RoadRouter.load_or_download(graph_path)

        self.assertIsInstance(error.exception.__cause__, OSError)

    @staticmethod
    def _make_router():
        graph = nx.MultiDiGraph()
        graph.add_node(1, x=127.05, y=37.65)
        boundary = box(127.0, 37.6, 127.1, 37.7)
        return RoadRouter(graph, boundary, Path("nowon.graphml"))


if __name__ == "__main__":
    unittest.main()

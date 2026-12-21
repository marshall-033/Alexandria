import math
import unittest

from app.services.plan_routing import (
    JunctionBox,
    PointRoute,
    RoutingParams,
    edge_pos,
    perimeter,
    perimeter_coord,
    perimeter_distance,
    project_to_perimeter,
    route_plan,
    route_plan_full,
)


def wall_point(pid, room, ptype, edge, offset, z, qty=1):
    return {"id": pid, "room": room, "type": ptype, "mount": "wall",
            "edge": edge, "offset": offset, "z": z, "qty": qty}


def ceiling_point(pid, room, ptype, x, y, z, qty=1):
    return {"id": pid, "room": room, "type": ptype, "mount": "ceiling",
            "x": x, "y": y, "z": z, "qty": qty}


def room(rid, poly, floor="f1", height=2.7, wall=0.12):
    return {"id": rid, "floor": floor, "name": rid, "height": height,
            "wall": wall, "poly": poly}


R1 = [[0, 0], [4, 0], [4, 3], [0, 3]]
R2 = [[4.12, 0], [8.12, 0], [8.12, 3], [4.12, 3]]


def doc(rooms, points, openings=None, floors=None):
    return {
        "version": 1,
        "floors": floors or [{"id": "f1", "name": "F1", "elevation": 0}],
        "rooms": rooms,
        "openings": openings or [],
        "points": points,
    }


class TestHelpers(unittest.TestCase):
    def test_perimeter(self):
        self.assertAlmostEqual(perimeter(R1), 14.0)

    def test_l_shape_perimeter(self):
        lshape = [[0, 0], [6, 0], [6, 3], [3, 3], [3, 6], [0, 6]]
        self.assertEqual(len(lshape), 6)
        self.assertAlmostEqual(perimeter(lshape), 24.0)

    def test_perimeter_coord(self):
        self.assertAlmostEqual(perimeter_coord(R1, 0, 2.0), 2.0)
        self.assertAlmostEqual(perimeter_coord(R1, 3, 0.5), 11.5)
        # clamp beyond the edge length
        self.assertAlmostEqual(perimeter_coord(R1, 0, 100.0), 4.0)
        self.assertAlmostEqual(perimeter_coord(R1, 0, -3.0), 0.0)

    def test_edge_pos_clamps(self):
        self.assertEqual(edge_pos(R1, 0, 100.0), (4.0, 0.0))
        self.assertEqual(edge_pos(R1, 0, -5.0), (0.0, 0.0))

    def test_perimeter_distance(self):
        self.assertAlmostEqual(perimeter_distance(R1, 1.0, 2.0), 1.0)
        self.assertAlmostEqual(perimeter_distance(R1, 2.0, 11.5), 4.5)
        # shorter of the two ways around: 11.5 -> 2.0 is 4.5, not 9.5
        self.assertAlmostEqual(perimeter_distance(R1, 11.5, 2.0), 4.5)
        self.assertAlmostEqual(perimeter_distance(R1, 0.0, 14.0), 0.0)

    def test_project_to_perimeter_l_shape(self):
        lshape = [[0, 0], [6, 0], [6, 3], [3, 3], [3, 6], [0, 6]]
        edge, offset = project_to_perimeter(lshape, (1, 1))
        self.assertEqual(edge, 0)
        self.assertAlmostEqual(offset, 1.0)

        edge, offset = project_to_perimeter(lshape, (2, 4))
        self.assertEqual(edge, 3)
        self.assertAlmostEqual(offset, 1.0)

        edge, offset = project_to_perimeter(lshape, (-1, 2))
        self.assertEqual(edge, 5)
        self.assertAlmostEqual(offset, 4.0)


class TestRouting(unittest.TestCase):
    def test_1_single_room_length(self):
        # perimeter coords: panel s=4+3+4+0.5=11.5, outlet s=2.0
        # shorter perimeter way = 4.5; under-ceiling = 2.55
        # panel drop = |2.55-1.6| = 0.95, outlet drop = |2.55-0.3| = 2.25
        # T = 0.95 + 4.5 + 0.5 = 5.95; branch = 2.25 + 0.3 = 2.55
        # length = 5.95 + 2.55 = 8.5
        d = doc(
            [room("r1", R1)],
            [
                wall_point("pp", "r1", "panel", 3, 0.5, 1.6),
                wall_point("p1", "r1", "outlet", 0, 2.0, 0.3),
            ],
        )
        res = route_plan(d)
        self.assertNotIn("pp", res)
        r = res["p1"]
        self.assertTrue(r.reachable)
        self.assertAlmostEqual(r.length, 8.5)
        self.assertEqual(r.group, "r1:socket")
        self.assertIsNone(r.reason)
        self.assertEqual(r.path[0], (0.0, 2.5))
        self.assertEqual(r.path[-1], (2.0, 0.0))

    def test_2_two_outlets_same_group_sum(self):
        # panel s=12.5 z=1.55 -> drop 1.0; both outlets trunk 2.5 (tie, first wins)
        # T = 1.0 + 2.5 + 0.5 = 4.0
        # A qty1: branch = 0 + 2.2 + 0.3 = 2.5, share 1.0 -> 3.5
        # B qty3: branch = (5.0 + 2.2 + 0.3)*3 = 22.5, share 3.0 -> 25.5
        # group total = 4.0 + 2.5 + 22.5 = 29.0 == 3.5 + 25.5
        d = doc(
            [room("r1", R1)],
            [
                wall_point("pp", "r1", "panel", 3, 1.5, 1.55),
                wall_point("a", "r1", "outlet", 0, 1.0, 0.35, qty=1),
                wall_point("b", "r1", "outlet", 2, 3.0, 0.35, qty=3),
            ],
        )
        res = route_plan(d)
        self.assertEqual(res["a"].group, "r1:socket")
        self.assertEqual(res["b"].group, "r1:socket")
        self.assertAlmostEqual(res["a"].length, 3.5)
        self.assertAlmostEqual(res["b"].length, 25.5)
        self.assertAlmostEqual(res["a"].length + res["b"].length, 29.0)

    def test_3_two_rooms_with_door(self):
        # door centre on r1 edge1: offset 1.4 -> plan (4, 1.4)
        # r1 s=5.4, source s=11.5 -> 6.1; crossing 0.12; r2 s=12.6 -> outlet 3.4
        # trunk = 6.1 + 0.12 + 3.4 = 9.62
        # T = 1.0 + 9.62 + 0.5 = 11.12; branch = 2.2 + 0.3 = 2.5 -> 13.62 -> 13.6
        d = doc(
            [room("r1", R1), room("r2", R2)],
            [
                wall_point("pp", "r1", "panel", 3, 0.5, 1.55),
                wall_point("p2", "r2", "outlet", 0, 2.0, 0.35),
            ],
            openings=[{"id": "d1", "room": "r1", "kind": "door", "edge": 1,
                       "offset": 1.0, "width": 0.8, "height": 2.1, "sill": 0}],
        )
        res = route_plan(d)
        self.assertTrue(res["p2"].reachable)
        self.assertAlmostEqual(res["p2"].length, 13.6)
        self.assertTrue(any(abs(x - 4.0) < 1e-9 and abs(y - 1.4) < 1e-9
                            for x, y in res["p2"].path))
        self.assertEqual(res["p2"].path[0], (0.0, 2.5))

        # same-position outlet inside r1 is much shorter
        d1 = doc(
            [room("r1", R1)],
            [
                wall_point("pp", "r1", "panel", 3, 0.5, 1.55),
                wall_point("p1", "r1", "outlet", 0, 2.0, 0.35),
            ],
        )
        self.assertGreater(res["p2"].length, route_plan(d1)["p1"].length)

    def test_4_two_rooms_shared_wall(self):
        # shared wall midpoint (4, 1.5); r1 s=5.5, r2 s=12.5, cost 0.12
        # trunk = 6.0 + 0.12 + 3.5 = 9.62; length = 1.0 + 9.62 + 0.5 + 2.2 + 0.3 = 13.62
        d = doc(
            [room("r1", R1), room("r2", R2)],
            [
                wall_point("pp", "r1", "panel", 3, 0.5, 1.55),
                wall_point("p2", "r2", "outlet", 0, 2.0, 0.35),
            ],
        )
        res = route_plan(d)
        self.assertTrue(res["p2"].reachable)
        self.assertAlmostEqual(res["p2"].length, 13.6)
        self.assertIn((4.0, 1.5), res["p2"].path)

    def test_5_other_floor_unreachable(self):
        floors = [{"id": "f1", "name": "F1", "elevation": 0},
                  {"id": "f2", "name": "F2", "elevation": 3}]
        d = doc(
            [room("r1", R1, "f1"), room("r2", R2, "f2")],
            [
                wall_point("pp", "r1", "panel", 3, 0.5, 1.55),
                wall_point("p2", "r2", "outlet", 0, 2.0, 0.35),
            ],
            floors=floors,
        )
        res = route_plan(d)
        self.assertFalse(res["p2"].reachable)
        self.assertIsNone(res["p2"].length)
        self.assertEqual(res["p2"].reason, "unreachable")
        self.assertEqual(res["p2"].path, [])

    def test_6_no_panel(self):
        d = doc(
            [room("r1", R1)],
            [wall_point("p1", "r1", "outlet", 0, 2.0, 0.3)],
        )
        res = route_plan(d)
        self.assertFalse(res["p1"].reachable)
        self.assertIsNone(res["p1"].length)
        self.assertEqual(res["p1"].reason, "no_panel")

    def test_7_net_star_and_sources(self):
        # panel_weak drop 1.0, point drop 2.2, reserves 0.5 + 0.3
        # lan1 trunk 4.5 -> 1.0+4.5+2.2+0.5+0.3 = 8.5
        # lan2 trunk 5.5 -> 9.5 (independent home run)
        d = doc(
            [room("r1", R1)],
            [
                wall_point("pw", "r1", "panel_weak", 3, 0.5, 1.55),
                wall_point("l1", "r1", "lan", 0, 2.0, 0.35),
                wall_point("l2", "r1", "lan", 0, 3.0, 0.35),
            ],
        )
        res = route_plan(d)
        self.assertEqual(res["l1"].group, "net:l1")
        self.assertEqual(res["l2"].group, "net:l2")
        self.assertAlmostEqual(res["l1"].length, 8.5)
        self.assertAlmostEqual(res["l2"].length, 9.5)

        # panel_weak preferred over panel even when panel is closer
        d2 = doc(
            [room("r1", R1)],
            [
                wall_point("pp", "r1", "panel", 3, 2.5, 1.55),
                wall_point("pw", "r1", "panel_weak", 3, 0.5, 1.55),
                wall_point("l1", "r1", "lan", 0, 2.0, 0.35),
            ],
        )
        self.assertAlmostEqual(route_plan(d2)["l1"].length, 8.5)

        # fallback to panel when no panel_weak
        d3 = doc(
            [room("r1", R1)],
            [
                wall_point("pp", "r1", "panel", 3, 0.5, 1.55),
                wall_point("l1", "r1", "lan", 0, 2.0, 0.35),
            ],
        )
        self.assertAlmostEqual(route_plan(d3)["l1"].length, 8.5)

    def test_8_ceiling_light_with_switch(self):
        # light (2,1.5) projects to edge0 offset2 -> ceil_len 0.15+1.5=1.65
        # switch s=13.5 trunk 2.0 is entry; light trunk 4.5
        # T = 1.0+2.0+0.5 = 3.5; branches 1.95 and 2.5+1.65+0.3=4.45
        # shares 1.75 -> switch 3.7, light 6.2
        d = doc(
            [room("r1", R1)],
            [
                wall_point("pp", "r1", "panel", 3, 0.5, 1.55),
                ceiling_point("light", "r1", "light", 2.0, 1.5, 2.7),
                wall_point("sw", "r1", "switch", 3, 2.5, 0.9),
            ],
        )
        res = route_plan(d)
        self.assertEqual(res["light"].group, "floor-f1:light")
        self.assertEqual(res["sw"].group, "floor-f1:light")
        self.assertAlmostEqual(res["sw"].length, 3.7)
        self.assertAlmostEqual(res["light"].length, 6.2)
        self.assertAlmostEqual(res["sw"].length + res["light"].length, 9.9)
        self.assertEqual(res["light"].path[-1], (2.0, 1.5))

    def test_9_qty_weighting(self):
        # panel drop 1.0, trunk 4.5, T = 6.0; point drop 2.2
        # qty2 branch = (2.2+0.3)*2 = 5.0 -> length 11.0
        d = doc(
            [room("r1", R1)],
            [
                wall_point("pp", "r1", "panel", 3, 0.5, 1.55),
                wall_point("o2", "r1", "outlet", 0, 2.0, 0.35, qty=2),
            ],
        )
        res = route_plan(d)
        self.assertAlmostEqual(res["o2"].length, 11.0)

        # same point with qty1: 6.0 + 2.5 = 8.5
        d1 = doc(
            [room("r1", R1)],
            [
                wall_point("pp", "r1", "panel", 3, 0.5, 1.55),
                wall_point("o1", "r1", "outlet", 0, 2.0, 0.35, qty=1),
            ],
        )
        self.assertAlmostEqual(route_plan(d1)["o1"].length, 8.5)

    def test_empty_and_no_points(self):
        self.assertEqual(route_plan({}), {})
        self.assertEqual(route_plan(doc([], [])), {})
        d = doc([room("r1", R1)], [wall_point("pp", "r1", "panel", 3, 0.5, 1.6)])
        self.assertEqual(route_plan(d), {})

    def test_default_params(self):
        p = RoutingParams()
        self.assertEqual(p.ceiling_offset, 0.15)
        self.assertEqual(p.panel_reserve, 0.5)
        self.assertEqual(p.point_reserve, 0.3)
        self.assertEqual(p.box_max_points, 6)


class TestJunctionBoxes(unittest.TestCase):
    def test_1_eight_outlets_two_boxes(self):
        # panel edge3 offset0.5 z=1.05: s=11.5, drop=1.5
        # outlet offsets 0.5..4.0, z=0.35 -> point drop 2.2; entry o1 s=0.5
        # trunk(entry)=perp_dist(11.5, 0.5)=3.0; T=1.5+3.0+0.5=5.0
        # box1 at s=0.5 (o1..o6), box2 at s=3.5 (o7,o8); link=3.0
        # shared = T+link = 8.0; share per point = 8.0/8 = 1.0
        # branches chunk1 (box 0.5): dists 0,.5,1,1.5,2,2.5 + 2.5 -> 2.5..5.0
        # branches chunk2 (box 3.5): dists 0,.5 + 2.5 -> 2.5, 3.0
        # lengths: 3.5, 4.0, 4.5, 5.0, 5.5, 6.0, 3.5, 4.0
        # sum = 36.0 = T + link + sum(branches) = 5.0+3.0+28.0
        pts = [wall_point(f"o{i}", "r1", "outlet", 0, 0.5 * i, 0.35)
               for i in range(1, 9)]
        d = doc([room("r1", R1)],
                [wall_point("pp", "r1", "panel", 3, 0.5, 1.05)] + pts)
        res, boxes = route_plan_full(d, RoutingParams(box_max_points=6))
        self.assertEqual(len(boxes), 2)
        self.assertEqual(boxes[0].id, "РК-1")
        self.assertEqual(boxes[0].points, [f"o{i}" for i in range(1, 7)])
        self.assertEqual(boxes[1].id, "РК-2")
        self.assertEqual(boxes[1].points, ["o7", "o8"])
        for b in boxes:
            self.assertIsInstance(b, JunctionBox)
        expected = {"o1": 3.5, "o2": 4.0, "o3": 4.5, "o4": 5.0,
                    "o5": 5.5, "o6": 6.0, "o7": 3.5, "o8": 4.0}
        for pid, val in expected.items():
            self.assertTrue(res[pid].reachable)
            self.assertAlmostEqual(res[pid].length, val)
            self.assertIsNotNone(res[pid].box)
        for i in range(1, 7):
            self.assertEqual(res[f"o{i}"].box, "РК-1")
        self.assertEqual(res["o7"].box, "РК-2")
        self.assertEqual(res["o8"].box, "РК-2")
        self.assertAlmostEqual(sum(r.length for r in res.values()), 36.0)
        # path of a second-chunk member passes through box2 position
        self.assertIn((3.5, 0.0), res["o8"].path)
        self.assertEqual(res["o8"].path[-1], (4.0, 0.0))

    def test_2_numbering_socket_light_and_next_room(self):
        # r1 socket box -> РК-1; r1 light group (entry sw s=13.5, light s=2.0)
        # -> РК-2 with points [sw, light]; r2 socket box -> РК-3
        d = doc(
            [room("r1", R1), room("r2", R2)],
            [
                wall_point("pp", "r1", "panel", 3, 0.5, 1.55),
                wall_point("o1", "r1", "outlet", 0, 1.0, 0.35),
                ceiling_point("light", "r1", "light", 2.0, 1.5, 2.7),
                wall_point("sw", "r1", "switch", 3, 2.5, 0.9),
                wall_point("o2", "r2", "outlet", 0, 2.0, 0.35),
            ],
        )
        res, boxes = route_plan_full(d)
        self.assertEqual([b.id for b in boxes], ["РК-1", "РК-2", "РК-3"])
        self.assertEqual([b.group for b in boxes],
                         ["r1:socket", "floor-f1:light", "r2:socket"])
        self.assertEqual([b.room for b in boxes], ["r1", "r1", "r2"])
        self.assertEqual(boxes[0].points, ["o1"])
        self.assertEqual(boxes[1].points, ["sw", "light"])
        self.assertEqual(boxes[2].points, ["o2"])
        self.assertEqual(res["o1"].box, "РК-1")
        self.assertEqual(res["sw"].box, "РК-2")
        self.assertEqual(res["light"].box, "РК-2")
        self.assertEqual(res["o2"].box, "РК-3")

    def test_2b_lights_of_floor_share_one_line(self):
        # свет двух помещений — одна линия (один автомат), коробки — в своих помещениях
        d = doc(
            [room("r1", R1), room("r2", R2)],
            [
                wall_point("pp", "r1", "panel", 3, 0.5, 1.55),
                ceiling_point("l1", "r1", "light", 2.0, 1.5, 2.7),
                ceiling_point("l2", "r2", "light", R2[0][0] + 1.0, 1.5, 2.7),
            ],
        )
        res, boxes = route_plan_full(d)
        self.assertEqual(res["l1"].group, res["l2"].group)
        self.assertEqual(sorted(b.room for b in boxes if b.group == res["l1"].group), ["r1", "r2"])

    def test_3_appliance_and_lan_no_box(self):
        d = doc(
            [room("r1", R1)],
            [
                wall_point("pp", "r1", "panel", 3, 0.5, 1.55),
                wall_point("ap", "r1", "appliance", 0, 1.0, 0.35),
                wall_point("l1", "r1", "lan", 0, 2.0, 0.35),
            ],
        )
        res, boxes = route_plan_full(d)
        self.assertEqual(boxes, [])
        self.assertTrue(res["ap"].reachable)
        self.assertIsNone(res["ap"].box)
        self.assertTrue(res["l1"].reachable)
        self.assertIsNone(res["l1"].box)

    def test_4_single_chunk_identical_to_route_plan(self):
        # same scenario as test_1: single socket chunk, length stays 8.5
        d = doc(
            [room("r1", R1)],
            [
                wall_point("pp", "r1", "panel", 3, 0.5, 1.6),
                wall_point("p1", "r1", "outlet", 0, 2.0, 0.3),
            ],
        )
        old = route_plan(d)
        res, boxes = route_plan_full(d)
        self.assertEqual(res, old)
        self.assertAlmostEqual(res["p1"].length, 8.5)
        self.assertEqual(len(boxes), 1)
        self.assertEqual(boxes[0].id, "РК-1")
        self.assertEqual(boxes[0].points, ["p1"])
        self.assertEqual(res["p1"].box, "РК-1")

    def test_5_box_pos_on_wall_and_z(self):
        pts = [wall_point(f"o{i}", "r1", "outlet", 0, 0.5 * i, 0.35)
               for i in range(1, 9)]
        d = doc([room("r1", R1)],
                [wall_point("pp", "r1", "panel", 3, 0.5, 1.05)] + pts)
        _, boxes = route_plan_full(d, RoutingParams(box_max_points=6))
        self.assertEqual(len(boxes), 2)
        for b in boxes:
            self.assertEqual(b.pos, edge_pos(R1, b.edge, b.offset))
            self.assertAlmostEqual(b.z, 2.7 - 0.15)
            self.assertEqual(b.edge, 0)
        self.assertEqual(boxes[0].pos, (0.5, 0.0))
        self.assertAlmostEqual(boxes[0].offset, 0.5)
        self.assertEqual(boxes[1].pos, (3.5, 0.0))
        self.assertAlmostEqual(boxes[1].offset, 3.5)

    def test_6_unreachable_not_boxed_not_counted(self):
        far = [[20, 0], [24, 0], [24, 3], [20, 3]]
        pts = [wall_point(f"a{i}", "r1", "outlet", 0, 0.5 * i, 0.35)
               for i in range(1, 5)]
        pts += [wall_point(f"b{i}", "r2", "outlet", 0, 0.5 * i, 0.35)
                for i in range(1, 4)]
        d = doc(
            [room("r1", R1), room("r2", far)],
            [wall_point("pp", "r1", "panel", 3, 0.5, 1.05)] + pts,
        )
        res, boxes = route_plan_full(d, RoutingParams(box_max_points=6))
        self.assertEqual(len(boxes), 1)
        self.assertEqual(boxes[0].id, "РК-1")
        self.assertEqual(boxes[0].room, "r1")
        self.assertEqual(boxes[0].points, ["a1", "a2", "a3", "a4"])
        for i in range(1, 4):
            r = res[f"b{i}"]
            self.assertFalse(r.reachable)
            self.assertIsNone(r.box)
            self.assertEqual(r.reason, "unreachable")
            self.assertEqual(r.path, [])
        for i in range(1, 5):
            self.assertEqual(res[f"a{i}"].box, "РК-1")


if __name__ == "__main__":
    unittest.main()


class TestRisersAndOverrides(unittest.TestCase):
    """Стояки между этажами и ручные правки трасс. Числа — расчёт вручную в комментариях."""

    PANEL = wall_point("pp", "r1", "panel", 3, 0.5, 1.6)  # s = 11.5, опуск щита 0.95

    def two_floors(self, risers):
        d = doc(
            [room("r1", R1, floor="f1"), room("r2", R1, floor="f2")],
            [self.PANEL, wall_point("o1", "r2", "outlet", 0, 2.0, 0.3)],
            floors=[{"id": "f1", "name": "F1", "elevation": 0}, {"id": "f2", "name": "F2", "elevation": 3}],
        )
        d["risers"] = risers
        return d

    def test_riser_connects_floors(self):
        # стояк (0.5, 0.5): на стене s = 0.5, подход 0.5 на каждом этаже
        # F1: 11.5 → 0.5 = 3.0; стояк 0.5 + 3 + 0.5 = 4.0; F2: 0.5 → 2.0 = 1.5 → магистраль 8.5
        # T = 0.95 + 8.5 + 0.5 = 9.95; отвод 2.25 + 0.3 = 2.55 → 12.5
        res = route_plan(self.two_floors([{"id": "s1", "name": "Стояк", "x": 0.5, "y": 0.5}]))
        r = res["o1"]
        self.assertTrue(r.reachable)
        self.assertAlmostEqual(r.length, 12.5)
        self.assertEqual(r.floors, ["f1", "f2"])
        self.assertIn((0.5, 0.5), r.path)
        self.assertEqual([f for f, _ in r.legs], ["f1", "f2"])
        self.assertEqual(r.legs[0][1][-1], (0.5, 0.5))
        self.assertEqual(r.legs[1][1][0], (0.5, 0.5))

    def test_no_riser_other_floor_unreachable(self):
        r = route_plan(self.two_floors([]))["o1"]
        self.assertFalse(r.reachable)
        self.assertEqual(r.reason, "unreachable")

    def test_riser_far_from_rooms_ignored(self):
        r = route_plan(self.two_floors([{"id": "s1", "name": "Стояк", "x": 20, "y": 20}]))["o1"]
        self.assertFalse(r.reachable)

    def one_room(self, points, overrides=None):
        d = doc([room("r1", R1)], [self.PANEL, *points])
        if overrides is not None:
            d["route_overrides"] = overrides
        return d

    def test_via_waypoint_detour(self):
        # без правки 8.5 (тест 1). Точка трассы: стена 1, отступ 1.5 → (4, 1.5), s = 5.5
        # щит 11.5 → 5.5 = 6.0, затем 5.5 → 2.0 = 3.5: магистраль 9.5 вместо 4.5 → +5.0 → 13.5
        o1 = wall_point("o1", "r1", "outlet", 0, 2.0, 0.3)
        base = route_plan(self.one_room([o1]))["o1"]
        self.assertAlmostEqual(base.length, 8.5)
        self.assertFalse(base.manual)
        ov = [{"line": "r1:socket", "via": [{"room": "r1", "edge": 1, "offset": 1.5}], "boxes": []}]
        r = route_plan(self.one_room([o1], ov))["o1"]
        self.assertAlmostEqual(r.length, 13.5)
        self.assertTrue(r.manual)
        self.assertIn((4.0, 1.5), r.path)

    def test_box_override(self):
        # коробка перенесена на стену 2, отступ 1 → (3, 3), s = 8
        # T = 0.95 + |11.5 − 8| 3.5 + 0.5 = 4.95; отводы: o1 6 + 2.55 = 8.55, o2 5 + 2.55 = 7.55
        # доли магистрали по 2.475 → o1 11.025, o2 10.025
        pts = [wall_point("o1", "r1", "outlet", 0, 2.0, 0.3), wall_point("o2", "r1", "outlet", 0, 3.0, 0.3)]
        ov = [{"line": "r1:socket", "via": [], "boxes": [{"room": "r1", "edge": 2, "offset": 1.0}]}]
        res, boxes = route_plan_full(self.one_room(pts, ov))
        self.assertEqual(len(boxes), 1)
        self.assertTrue(boxes[0].manual)
        self.assertEqual(boxes[0].pos, edge_pos(R1, 2, 1.0))
        self.assertAlmostEqual(res["o1"].length, 11.0)
        self.assertAlmostEqual(res["o2"].length, 10.0)
        self.assertAlmostEqual(res["o1"].length + res["o2"].length, 21.0, delta=0.11)  # 4.95 + 8.55 + 7.55
        self.assertIn((3.0, 3.0), res["o2"].path)

    def test_invalid_overrides_ignored(self):
        pts = [wall_point("o1", "r1", "outlet", 0, 2.0, 0.3)]
        base = route_plan(self.one_room(pts))["o1"]
        ov = [
            {"line": "zz:socket", "via": [{"room": "r1", "edge": 1, "offset": 1.0}], "boxes": []},
            {"line": "r1:socket", "via": [{"room": "nope", "edge": 0, "offset": 1.0}, {"room": "r1", "edge": 9, "offset": 1.0}],
             "boxes": [{"room": "nope", "edge": 0, "offset": 1}]},
        ]
        r = route_plan(self.one_room(pts, ov))["o1"]
        self.assertAlmostEqual(r.length, base.length)
        self.assertEqual(r.path, base.path)
        self.assertFalse(r.manual)

    def test_net_point_via(self):
        # слаботочка от щита (шкафа нет): без правки 11.5 → 2.0 = 4.5; через (4, 1.5) — 9.5 (+5)
        n1 = wall_point("n1", "r1", "lan", 0, 2.0, 0.3)
        base = route_plan(self.one_room([n1]))["n1"]
        ov = [{"line": "net:n1", "via": [{"room": "r1", "edge": 1, "offset": 1.5}], "boxes": []}]
        r = route_plan(self.one_room([n1], ov))["n1"]
        self.assertAlmostEqual(r.length - base.length, 5.0, delta=0.11)
        self.assertTrue(r.manual)

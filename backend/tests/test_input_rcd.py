from app.services.electrical import select_input_rcd


def test_input_rcd_not_below_main_breaker():
    for main_a, rcd_a in ((25, 25), (32, 32), (40, 40), (50, 63), (63, 63), (80, 80)):
        assert select_input_rcd(main_a) == rcd_a

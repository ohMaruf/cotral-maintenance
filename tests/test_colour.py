from PIL import Image, ImageDraw

from cotral_maintenance.explorer.colour import has_navy_near, navy_spots

NAVY = (28, 45, 110)
GREEN = (40, 160, 90)


def strip(*signs: tuple[tuple[int, int, int, int], tuple[int, int, int]]) -> Image.Image:
    image = Image.new("RGB", (600, 200), (200, 200, 190))
    draw = ImageDraw.Draw(image)
    for box, colour in signs:
        draw.rectangle(box, fill=colour)
    return image


def test_a_navy_panel_is_a_spot_at_its_centre():
    spots = navy_spots(strip(((300, 60, 330, 110), NAVY)))

    assert len(spots) == 1
    assert abs(spots[0].x - 315) <= 6 and abs(spots[0].y - 85) <= 6
    assert abs(spots[0].top - 60) <= 6


def test_a_green_panel_and_a_navy_line_are_not_spots():
    assert navy_spots(strip(((100, 60, 130, 110), GREEN), ((0, 150, 600, 156), NAVY))) == []


def test_navy_near_a_point():
    image = strip(((300, 60, 330, 110), NAVY))

    assert has_navy_near(image, 320, 90)
    assert not has_navy_near(image, 100, 90)

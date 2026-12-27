"""Bake the collision-aligned evacuation floor PNGs. Run as python -m pc.bake_run_gun_ground."""
from math import ceil
from pathlib import Path

from PIL import Image, ImageChops, ImageOps

from game_core.modes.run_gun.stage import STAGES
from game_core.modes.run_gun.terrain import build_terrain
from game_core.modes.run_gun.terrain_art import CHUNK_WIDTH as WIDTH, COLUMNS, GROUND_TOP as TOP, SEAM


ART = Path(__file__).resolve().parents[1] / 'assets/images/modes/run_gun'
MATERIALS = ('steel', 'steel', 'rock', 'masonry', 'ice', 'steel', 'masonry', 'rock', 'masonry', 'steel',
             'fungus', 'skyrock')
TONES = ((175,182,183), (155,185,182), (134,174,179), (181,179,164), (178,214,230),
         (215,153,121), (154,165,190), (214,148,127), (145,188,160), (146,166,207),
         (156,218,196), (234,214,172))
SHELVES = {'steel': 'walkway', 'rock': 'basalt_shelf', 'ice': 'glacier_shelf', 'masonry': 'viaduct',
           'fungus': 'fungal_cap', 'skyrock': 'sky_deck'}


def bake(stage, directory, scale=2):
    terrain = build_terrain(stage)
    material = MATERIALS[stage]
    source = Image.open(ART / f'terrain_{material}.png').convert('RGB').resize((240 * scale, 240 * scale), Image.Resampling.LANCZOS)
    tile = Image.new('RGB', (WIDTH * scale, 240 * scale))
    tile.paste(ImageOps.mirror(source))
    tile.paste(source, (240 * scale, 0))
    tile = ImageChops.multiply(tile, Image.new('RGB', tile.size, TONES[stage]))
    # A piece of the painted top plate follows the collision edge, including sloping spans.
    shelf = Image.open(ART / 'scenery' / f'{SHELVES[material]}.png').convert('RGB')
    rim_top, rim_bottom = (round(shelf.height * .16), round(shelf.height * .25)) if material in ('fungus', 'skyrock') else (7, 27)
    rim = shelf.crop((shelf.width//5, rim_top, shelf.width*4//5, rim_bottom)).resize(
        (240 * scale, 5 * scale), Image.Resampling.LANCZOS)
    count = ceil(STAGES[stage][1] / WIDTH) + 1
    height = SEAM - TOP
    width = WIDTH * scale
    cell_height = height * scale
    size = width * COLUMNS, ceil(count / COLUMNS) * cell_height
    sheet, alpha = Image.new('RGB', size), Image.new('L', size)
    for i in range(count):
        ox, oy = (i % COLUMNS) * width, (i // COLUMNS) * cell_height
        sheet.paste(tile.crop((0, 0, width, cell_height)), (ox, oy))
        for x in range(width):
            y = (terrain.floor_y(i * WIDTH + x // scale) - TOP) * scale
            alpha.paste(255, (ox+x, oy+y, ox+x+1, oy+cell_height))
            j = x % rim.width
            sheet.paste(rim.crop((j, 0, j+1, rim.height)), (ox+x, oy+y))
    indexed = sheet.quantize(255)
    # Reserve index 255 for transparency. Pillow truncates tRNS to the palette length.
    palette = indexed.getpalette()
    indexed.putpalette(palette + [0] * (3 * 256 - len(palette)))
    indexed.paste(255, mask=ImageOps.invert(alpha))
    indexed.save(directory / f'floor_{stage+1:02}.png', transparency=255, optimize=True)
    deep = Image.new('RGB', (width, 240 * scale))
    deep.paste(tile, (0, -(height % 240) * scale))
    deep.paste(tile, (0, (240 - height % 240) * scale))
    deep.quantize(255).save(directory / f'depth_{stage+1:02}.png', optimize=True)


if __name__ == '__main__':
    output = ART / 'ground'
    output.mkdir(exist_ok=True)
    for index in range(len(STAGES)):
        bake(index, output)

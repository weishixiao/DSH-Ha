from pathlib import Path
from PIL import Image

source = Path(__file__).parents[1] / 'assets/brand/dsh-ha-icon.png'
target = Path(__file__).parent / 'Runner/Assets.xcassets/AppIcon.appiconset/AppIcon-1024.png'
image = Image.open(source)
assert image.size == (1024, 1024), image.size
image.convert('RGB').save(target)
output = Image.open(target)
assert output.size == (1024, 1024) and output.mode == 'RGB'
print(f'{target.name}: 1024x1024 RGB (no alpha)')

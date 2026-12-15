"""Side-by-side: reference quadrant (left) vs render (right) for each view; grid of 4."""
import sys
from PIL import Image, ImageDraw
pre = sys.argv[1]
ref = Image.open('/tmp/claude-0/-home-user/ddfd8751-e931-5eeb-b95f-31dc7d2365c3/images/1.webp').convert('RGB')
q = {'South': (0, 0, 667, 500), 'East': (668, 0, 1335, 500), 'North': (0, 501, 667, 1001), 'West': (668, 501, 1335, 1001)}
W, H = 667, 500
out = Image.new('RGB', (W * 2, H * 4), 'black')
for i, v in enumerate(['South', 'East', 'West', 'North']):
    out.paste(ref.crop(q[v]).resize((W, H)), (0, i * H))
    r = Image.open(f'{pre}_{v}.png').convert('RGB').resize((W, H))
    out.paste(r, (W, i * H))
    ImageDraw.Draw(out).text((W + 8, i * H + 8), v, fill='white')
out.save(f'{pre}_compare.png')

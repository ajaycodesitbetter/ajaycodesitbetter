# ASCII counter lettering from the approved artwork.
from functools import lru_cache
from pathlib import Path
import math
import random

from PIL import Image, ImageDraw, ImageFilter, ImageFont

FONTS = Path('/usr/share/fonts/truetype/dejavu')
@lru_cache(maxsize=None)
def mono(n):
    return ImageFont.truetype(str(FONTS / 'DejaVuSansMono.ttf'), n)

@lru_cache(maxsize=None)
def bold(n):
    return ImageFont.truetype(str(FONTS / 'DejaVuSansCondensed-Bold.ttf'), n)

def ascii_title(word,size,c1,c2,grid=5,soft=.46):
    ff=bold(size)
    l,t,r,b=ff.getbbox(word)
    Wd=r-l+20;Ht=b-t+20
    m=Image.new('L',(Wd,Ht));ImageDraw.Draw(m).text((10-l,10-t),word,font=ff,fill=255)
    cell=m.load()
    gy=grid+1
    R=random.Random(sum(map(ord,word))*103)
    fg=Image.new('RGBA',m.size); fd=ImageDraw.Draw(fg)
    # Low-contrast core maintains readability at GitHub mobile width.
    mid=tuple(int((a+b)*.5) for a,b in zip(c1,c2))
    fg.paste((*mid,255),(0,0,Wd,Ht),m.point(lambda p:int(p*soft)))
    glyph=Image.new('RGBA',m.size);gd=ImageDraw.Draw(glyph)
    for py in range(3,Ht-2,gy):
        for px in range(3,Wd-2,grid):
            ys=range(max(0,py-2), min(Ht,py+3))
            xs=range(max(0,px-2), min(Wd,px+3))
            coverage=sum(cell[i,j] for j in ys for i in xs)/(255*len(xs)*len(ys))
            if coverage<.13 or R.random()>.86+.13*coverage:continue
            z=.5+.44*math.sin(px*.013+py*.020)
            c=tuple(round(a*z+b*(1-z)) for a,b in zip(c1,c2))
            v=R.uniform(.58,1.06)
            c=tuple(min(255,round(k*v)) for k in c)
            gd.text((px,py),R.choice('.:+ox#*%'),font=mono(grid+4),anchor='mm',fill=(*c,int(155+95*coverage)))
    bump=glyph.filter(ImageFilter.GaussianBlur(.9))
    fg=Image.alpha_composite(fg,bump);fg=Image.alpha_composite(fg,glyph)
    return fg

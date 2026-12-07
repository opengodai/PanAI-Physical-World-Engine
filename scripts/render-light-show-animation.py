#!/usr/bin/env python3
"""Render an original decorative light-show animation, not flight simulation."""
import argparse
import math
from pathlib import Path
import random
import subprocess
import tempfile

from PIL import Image, ImageDraw, ImageFilter, ImageFont


def render(output, font):
    width, height, fps, count = 960, 540, 12, 96
    rng = random.Random(20261207)
    background = Image.new("RGB", (width,height))
    draw = ImageDraw.Draw(background)
    for y in range(height):
        t=y/height
        color=tuple(round(a+(b-a)*t) for a,b in zip((9,15,42),(47,41,68)))
        draw.line((0,y,width,y),fill=color)
    # Fictional, non-geographic skyline.
    draw.polygon([(0,410),(120,380),(240,407),(365,365),(495,398),(645,373),
                  (790,397),(960,367),(960,540),(0,540)],fill=(16,24,45))
    draw.polygon([(0,450),(180,432),(330,453),(490,427),(680,454),(820,430),
                  (960,445),(960,540),(0,540)],fill=(9,18,32))
    for _ in range(85):
        x,y = rng.randrange(width),rng.randrange(12,335)
        r=rng.choice((1,1,1,2))
        draw.ellipse((x,y,x+r,y+r),fill=rng.choice(((72,84,118),(94,102,133),(132,145,171))))
    draw.rectangle((0,490,width,540),fill=(8,13,26))
    draw.line((36,489,924,489),fill=(48,65,88),width=1)
    small=ImageFont.truetype(font,14)
    draw.text((36,506),"PANAI  /  LIGHT SHOW",font=small,fill=(147,175,193))
    draw.text((690,506),"VISUAL CONCEPT",font=small,fill=(147,175,193))

    # Raster lettering only. These are graphical pixels, not drone coordinates,
    # paths, navigation data, or a physical formation controller.
    mask=Image.new("L",(width,height))
    glyph=ImageDraw.Draw(mask)
    face=ImageFont.truetype(font,198)
    text="PanAI"
    bounds=glyph.textbbox((0,0),text,font=face)
    glyph.text(((width-(bounds[2]-bounds[0]))/2-bounds[0],200-(bounds[3]-bounds[1])/2-bounds[1]),
               text,font=face,fill=255)
    pixels=[(x,y) for y in range(50,350,12) for x in range(70,890,12) if mask.getpixel((x,y))>190]
    if len(pixels)<100:
        raise ValueError("Insufficient glyph pixels")
    phases=[rng.uniform(0,2*math.pi) for _ in pixels]
    output.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output) as tmp:
        temp=Path(tmp)
        for frame in range(count):
            t=frame/fps
            layer=Image.new("RGB",(width,height))
            dots=ImageDraw.Draw(layer)
            # A cyclic visual brightness wipe, with fixed graphic positions.
            for (x,y),phase in zip(pixels,phases):
                wave=.68+.32*math.cos(2*math.pi*t/8.-x/width*2*math.pi)
                shimmer=.92+.08*math.sin(2*math.pi*t/2.+phase)
                brightness=wave*shimmer
                blend=.5+.5*math.sin(x/width*math.pi+t*math.pi/4)
                color=tuple(round(brightness*(a+(b-a)*blend))
                            for a,b in zip((88,198,255),(205,240,255)))
                dots.ellipse((x-3,y-3,x+3,y+3),fill=color)
                dots.ellipse((x-1,y-1,x+1,y+1),fill=tuple(min(255,c+45) for c in color))
            glow=layer.filter(ImageFilter.GaussianBlur(7))
            from PIL import ImageChops
            image=ImageChops.add(ImageChops.add(background,glow),layer)
            image.save(temp/f"frame-{frame:03d}.png")
        pattern=str(temp/"frame-%03d.png")
        # Existing system ffmpeg, no network or installation.
        subprocess.run(["ffmpeg","-hide_banner","-loglevel","error","-y","-framerate",str(fps),
                        "-i",pattern,"-vf","palettegen=max_colors=160:stats_mode=full",
                        str(temp/"palette.png")],check=True,timeout=120)
        subprocess.run(["ffmpeg","-hide_banner","-loglevel","error","-y","-framerate",str(fps),
                        "-i",pattern,"-i",str(temp/"palette.png"),"-lavfi","paletteuse=dither=bayer:bayer_scale=4",
                        "-loop","0",str(output/"panai-light-show.gif")],check=True,timeout=120)
        subprocess.run(["ffmpeg","-hide_banner","-loglevel","error","-y","-framerate",str(fps),
                        "-i",pattern,"-c:v","libx264","-pix_fmt","yuv420p","-movflags","+faststart",
                        "-crf","22",str(output/"panai-light-show.mp4")],check=True,timeout=120)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("output",type=Path)
    p.add_argument("--font",type=Path,default=Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"))
    a=p.parse_args()
    render(a.output,a.font)

"""Original layered illustration and camera blocking for style-directed Shorts."""

import math
import re
from functools import lru_cache

from PIL import Image, ImageDraw

from .video_scenes import scene_setting


def color(value):
    if isinstance(value, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", value):
        return tuple(bytes.fromhex(value[1:]))
    return None


def mix(a, b, amount):
    return tuple(round(x + (y-x)*amount) for x, y in zip(a, b))


def visual_settings(style):
    style = style if isinstance(style, dict) else {}
    treatment = str(style.get("treatment") or "editorial").lower()
    ink = treatment == "ink-diorama"
    colors = [(19, 30, 42), (83, 122, 116), (244, 200, 126), (195, 86, 60)] if ink else [
        (28, 37, 66), (162, 115, 73), (245, 207, 141), (192, 73, 51)]
    supplied = style.get("palette")
    if isinstance(supplied, list):
        valid = [rgb for item in supplied[:8] if (rgb := color(item))]
        if valid:
            ordered = sorted(valid, key=lambda c: sum(v*w for v,w in zip(c,(.21,.72,.07))))
            colors = [mix((7, 12, 24), ordered[0], .54), ordered[len(ordered)//2],
                      mix(ordered[-1], (255, 244, 211), .23), valid[-1]]
    pace = {"fast": 1.65, "medium": 3.2, "slow": 5.0}.get(str(style.get("pace")), 3.2)
    try:
        cut = max(.75, min(12., float(style.get("shot_seconds", pace))))
    except (ValueError, TypeError):
        cut = pace
    return {"ink": ink, "colors": tuple(colors), "cut": cut,
            "dynamic": style.get("motion") == "dynamic", "pace": pace, "treatment": treatment,
            "subject": "block" if treatment == "block-world" else style.get("subject", "human"),
            "caption_position": style.get("caption_position", "bottom"),
            "caption_color": color(style.get("caption_color")) or (255, 246, 221)}


@lru_cache(maxsize=6)
def painted_set(width, height, setting, colors, ink):
    """Paint fixed brushwork once per set; camera crops animate independently."""
    dark, mid, light, accent = colors
    image = Image.new("RGB", (width, height))
    d = ImageDraw.Draw(image)
    for y in range(height):
        d.line((0,y,width,y), fill=mix(dark, mid, .25+.68*(1-abs(y/height-.45))))
    def poly(points, fill):
        d.polygon([(x*width,y*height) for x,y in points], fill=fill)
    def oval(box, fill):
        d.ellipse(tuple(v*(width if i%2 == 0 else height) for i,v in enumerate(box)), fill=fill)
    oval((.58,.16,.9,.16+.32*width/height), mix(mid, light, .8))
    for row in range(3):
        ridge = [(i/30, .48+row*.06 + .035*math.sin(i*.55+row)+.025*math.cos(i*.9)) for i in range(31)]
        poly([(0,1),*ridge,(1,1)],mix(mid,dark,.18+row*.18))
    # Engraved strokes follow the ridge rather than drifting through the frame.
    if not ink:
        for i in range(180):
            x=(i*.61803)%1
            y=.52+.075*((i*.4142)%1)+.033*math.sin(x*14)
            d.line((x*width,y*height,(x+.012)*width,(y-.009)*height),
                   fill=mix(mid,dark,.42),width=max(1,width//800))
    if setting in ("town","room"):
        for index in range(8):
            x = index*.17-.12
            y = .38 + .08*math.sin(index*2.2)
            coat = mix(dark, mid, .22+.15*(index%3))
            poly([(x,y),(x+.13,y-.012),(x+.13,.66),(x,.67)],coat)
            poly([(x-.02,y),(x+.065,y-.044),(x+.15,y-.008)],dark)
            poly([(x+.09,y+.02),(x+.13,y-.012),(x+.13,.66),(x+.09,.66)],mix(coat,dark,.48))
            for r in range(6):
                line_y=y+.02+r*.034
                d.line(((x+.005)*width,line_y*height,(x+.085)*width,(line_y-.004)*height),
                       fill=mix(coat,light,.13),width=max(1,width//600))
            for j in range(3):
                poly([(x+.016+j*.036,y+.034),(x+.032+j*.036,y+.032),(x+.032+j*.036,y+.08),(x+.016+j*.036,y+.081)],mix(mid,light,.45))
    elif setting == "forest":
        for i in range(15):
            x=i*.079-.05
            for k in range(3):
                y=.40+.1*math.cos(i)+k*.045
                poly([(x,y-.12),(x-.055-k*.009,y+.035),(x+.067+k*.009,y+.04)],mix(dark,mid,.20+.05*(i%4)))
    elif setting == "space":
        for i in range(70):
            x=(i*.618)%1; y=((i*.381+i*i*.013)%1)*.47
            d.point((x*width,y*height), fill=light)
    poly([(0,.64),(1,.575),(1,1),(0,1)],mix(dark,mid,.35))
    for i in range(140):
        x=((i*.61803)%1)*width
        y=(.64+((i*.4142)%1)*.36)*height
        span=width*(.008+.045*((i*.732)%1))
        d.line((x,y,x+span,y-(0 if setting=="ocean" else span*.2)),
               fill=mix(dark,mid,.3+(i%4)*.05), width=max(1,width//600))
    return image


def character(draw, x, floor, size, palette, ink, action, t, subject):
    dark, mid, light, accent = palette
    def points(coords):
        return [(x+a*size,floor+b*size) for a,b in coords]
    def polygon(coords, fill):
        draw.polygon(points(coords),fill=fill)
    def stroke(coords, fill, thickness):
        draw.line(points(coords),fill=fill,width=max(1,round(size*thickness)),joint="curve")
    def oval(box, fill, outline=None):
        draw.ellipse(points([box[:2],box[2:]]),fill=fill,outline=outline,width=max(1,round(size*.014)))
    oval((-.44,-.042,.62,.036),mix(dark,mid,.1))
    if subject == "abstract":
        for i in range(4):
            a=t*.18+i*math.pi/4
            polygon([(math.cos(a+j*math.pi/2)*(.47-i*.08),-.77+math.sin(a+j*math.pi/2)*(.58-i*.09))
                     for j in range(4)], (dark,mid,light,accent)[i])
        return
    walking = action in ("walk","run","escape")
    swing = math.sin(t*(5 if action=="run" else 2.8))*.2 if walking else .035
    reach = .20*(1-math.cos(min(t,1.35)*math.pi/1.35)) if action in ("discover","talk","celebrate") else .06
    coat = mix(mid,light,.30)
    for side in (-1,1):
        leg=[(side*.09,-.67),(side*.10+swing*side,-.36),(side*.16+swing*side,0),(side*.16+.074+swing*side,0)]
        stroke(leg,dark,.052 if ink else .12)
    if subject=="block":
        polygon([(-.21,-1.21),(.17,-1.21),(.17,-.65),(-.21,-.65)],coat)
        polygon([(-.19,-1.59),(.19,-1.59),(.19,-1.24),(-.19,-1.24)],light)
    elif ink:
        stroke([(-.045,-1.25),(-.12,-.96),(.005,-.68)],dark,.062)
        oval((-.245,-1.70,.16,-1.27),light,dark)
        polygon([(-.24,-1.54),(-.23,-1.68),(-.12,-1.76),(.08,-1.72),(.145,-1.62),(-.045,-1.64)],dark)
    else:
        polygon([(-.07,-1.27),(.13,-1.28),(.23,-1.12),(.126,-.89),(.25,-.60),(-.26,-.65),(-.22,-1.1)],dark)
        polygon([(-.04,-1.24),(.10,-1.24),(.16,-1.11),(.065,-.91),(.17,-.67),(-.15,-.68),(-.16,-1.12)],coat)
        polygon([(-.14,-1.17),(-.05,-1.18),(.13,-.70),(.035,-.68)],accent)
        polygon([(-.15,-1.57),(-.04,-1.68),(.115,-1.61),(.13,-1.51),(.19,-1.46),(.125,-1.44),(.09,-1.31),(-.04,-1.30),(-.13,-1.4)],light)
        polygon([(-.20,-1.44),(-.23,-1.60),(-.12,-1.72),(.075,-1.71),(.17,-1.61),(-.03,-1.58),(-.095,-1.42)],dark)
        polygon([(-.11,-1.53),(-.02,-1.48),(.038,-1.44),(.092,-1.44),(.066,-1.34),(-.026,-1.34)],mix(light,mid,.48))
        stroke([(.035,-1.55),(.08,-1.565),(.125,-1.548)],dark,.011)
        stroke([(.088,-1.398),(.128,-1.404)],dark,.009)
        for i in range(7):
            yy=-1.09+i*.058
            stroke([(-.117,yy),(-.065,yy-.036)],mix(coat,dark,.37),.007)
        stroke([(-.11,-1.08),(-.05,-.92),(-.12,-.75)],mix(dark,mid,.65),.015)
    for arm in ([(-.12,-1.13),(-.24,-.93),(-.20,-.78)],[(.09,-1.14),(.23,-.95),(.32+reach,-1.00-reach)]):
        stroke(arm,dark,.044 if ink else .085)
        if not ink: stroke(arm[:2],coat,.059)
        hx, hy = arm[-1]
        oval((hx-.035,hy-.03,hx+.038,hy+.032),light,dark)
    oval((.058,-1.55,.085,-1.523),dark)


def story_frame(scene, settings, t, number, width, height):
    colors = settings["colors"]
    dark, mid, light, accent = colors
    setting = scene_setting(scene)
    cut = settings["cut"]
    shot = (number + int(t/cut)) % 3
    phase = (t%cut)/cut
    phase = min(1.,phase * (1.22 if settings["pace"] < 2 else 1.0))
    ease = phase*phase*(3-2*phase)
    gain = .12 if settings["dynamic"] else .043
    zoom = (1.05,1.22,1.11)[shot]+gain*ease
    base = painted_set(width,height,setting,colors,settings["ink"])
    view_w,view_h = width/zoom,height/zoom
    x = (width-view_w)*(.30+.34*ease)
    y = (height-view_h)*(.42 if shot==1 else .52)
    image = base.resize((width,height),Image.Resampling.BILINEAR,box=(x,y,x+view_w,y+view_h))
    draw = ImageDraw.Draw(image)
    size = width*(.47,.60,.52)[shot]*(1+gain*ease)
    cx = width*(.40,.46,.34)[shot]
    floor = height*(.71,.78,.74)[shot]
    character(draw,cx,floor,size,colors,settings["ink"],scene.get("action"),t,settings["subject"])
    prop = scene.get("prop")
    if prop and prop != "none":
        from .video_scenes import draw_prop
        draw_prop(draw, {**scene,"action":""}, t,width,height)
    # A foreground occluder sets scale and moves faster than the rear set.
    edge = width*(.04+.025*ease)
    draw.polygon([(0,0),(edge*.55,0),(edge,height*.28),(edge*.34,height*.68),(edge*2,height),(0,height)], fill=dark)
    return image

"""Build two original, English Help inserts. Only the top 1920x1012 area is used."""
import itertools
import struct
import subprocess
import sys
from pathlib import Path

OUT = Path(sys.argv[1])
W, H = 1920, 1012

def text(x, y, value, size=30, color="#fff", anchor="middle", weight=700):
    return (f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" '
            f'text-anchor="{anchor}" font-weight="{weight}">{value}</text>')

def circle(x,y,r,fill,stroke="#777d83",sw=3):
    return f'<circle cx="{x}" cy="{y}" r="{r}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>'

def rect(x,y,w,h,r,fill,stroke="none",sw=2):
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>'

def controls(deck):
    # Housing, grips, stick wells, shoulder buttons and central controls.
    if deck:
        body = rect(504,265,912,357,82,"#101214")
        body += rect(506,258,908,356,82,"url(#shell)","#858b91",3)
        for transform in ("", "translate(1920 0) scale(-1 1)"):
            body += f'<g transform="{transform}"><path d="M654 259H588Q507 259 507 341V531Q507 613 589 613H654Z" fill="url(#grip)"/></g>'
        body += rect(655,264,610,343,14,"#090a0c","#60666b",2)
        body += rect(701,274,518,324,4,"url(#screen)")
        body += '<path d="M701 274H1100L820 598H701Z" opacity=".04" fill="white"/>'
        for x in (547,1279):
            body += rect(x,436,94,94,15,"#121416","#777e85",2)
            body += rect(x+3,440,88,88,12,"url(#pad)")
            for k in range(5):
                body += rect(x+20+13*k,546,6,23,3,"#0a0c0e","#494e52",1)
            body += rect(x+12,577,70,23,11,"#121416","#60666b",1)
        body += text(594,594,"STEAM",14)+text(1326,595,"• • •",18)
        body += circle(960,362,33,"none","#ff9b26",7)+circle(960,362,19,"#ff9b26","none")
        body += text(960,467,"STEAM DECK",49)+text(960,511,"CONTROLLER GUIDE",23,"#ff9b26")
        sticks=[(623,350),(1297,350)]
        dpad=(550,352)
        face=(1370,352)
        view,menu=561,1359
        top=285
    else:
        body = ('<path fill="url(#shell)" stroke="#81878d" stroke-width="3" '
                'd="M786 225C714 225 692 287 673 348C641 443 611 591 658 621'
                'C713 657 752 519 815 494Q960 477 1105 494C1168 519 1207 657 1262 621'
                'C1309 591 1279 443 1247 348C1228 287 1206 225 1134 225Q960 216 786 225Z"/>')
        for transform in ("", "translate(1920 0) scale(-1 1)"):
            body += f'<g transform="{transform}"><path d="M673 351C641 445 613 590 659 620C707 651 747 531 801 501Q733 482 673 351Z" fill="url(#grip)"/></g>'
        body += '<path d="M821 224Q878 228 917 277Q960 340 1003 277Q1042 228 1099 224" fill="#181b20" stroke="#686d73" stroke-width="2"/>'
        body += circle(960,270,32,"#111317")+circle(960,270,24,"#edf4ff","none")
        body += '<path d="M940 253Q966 261 980 289M980 253Q954 261 940 289" stroke="#1b1e22" stroke-width="6" fill="none"/>'
        body += rect(936,392,48,27,13,"#17191c","#777d83")
        body += text(960,413,"↑",23)
        sticks=[(772,335),(1058,431)]
        dpad=(862,433)
        face=(1148,333)
        view,menu=902,1018
        top=345
    for x,y in sticks:
        scale = .94 if deck else 1.22
        body += f'<g transform="translate({x} {y}) scale({scale})">'
        body += circle(0,0,41,"#0d1014","#757c83",2)+circle(0,0,35,"#0a0b0e","#32373e",3)
        body += circle(0,-3,30,"url(#pad)","#121519",2)+circle(0,-3,26,"none","#787f86",3).replace("<circle",'<circle stroke-dasharray="2 2"')
        body += circle(0,-3,21,"url(#cup)","#16191d",2)+"</g>"
    x,y=dpad
    body += f'<g transform="translate({x} {y}) scale({1 if deck else 1.22})">'
    if not deck:
        body += circle(0,0,41,"#0d0f11","#6a7078",2)+circle(0,0,35,"url(#cup)","#41464a",2)
    body += '<path d="M-11-32H11V-11H32V11H11V32H-11V11H-32V-11H-11Z" stroke="#101216" stroke-width="4" stroke-linejoin="round" fill="url(#cup)"/>'
    for angle in range(0,360,90):
        body += f'<path transform="rotate({angle})" d="M-5-19L0-25L5-19Z" fill="#959da4"/>'
    body += "</g>"
    x,y=face
    r=25 if deck else 43
    for dx,dy,letter,color in [(0,-r,"Y","#ffd053"),(r,0,"B","#ff7473"),(0,r,"A","#63ee98"),(-r,0,"X","#66cfff")]:
        body+=circle(x+dx,y+dy,16 if deck else 23,"url(#key)","#676d72",2)
        body+=text(x+dx,y+dy+8,letter,22 if deck else 27,color)
    for x in (view,menu):
        body+=rect(x-20,top-13,40,26,12,"#121416","#73787c")
    for i in (-5,0,5):
        body+=rect(menu-8,top+i-1,16,2,1,"white")
    body+=rect(view-9,top-7,13,10,1,"none","white")+rect(view-4,top-3,13,10,1,"#111","white")
    for x, name, direction in ((view, "VIEW", 1), (menu, "MENU", -1)):
        dx = 185 if deck else -6
        end = x + direction * dx
        ty = 201 if deck else 151
        lead = f"M{x} {top-15} H{end} V{ty+24}" if deck else f"M{x} {top-15} L{end} {ty+24}"
        body += (f'<path d="{lead}" fill="none" '
                 'stroke="#ff981c" stroke-width="3"/>')
        body += circle(x,top-15,5,"#ff981c","none")
        body += rect(end-54,ty-23,108,47,11,"#111213","#ff981c")
        body += text(end,ty+9,name,24)
    for side in range(2):
        x=(594 if deck else 779) if not side else (1326 if deck else 1141)
        y=239 if deck else 206
        for k in (0,1):
            body+=rect(x-58,y-17-k*38,116,33,13,"#32373c","#888f95")
            body+=text(x,y+7-k*38,("R" if side else "L")+(("1","2") if deck else ("B","T"))[k],23)
    if not deck:
        body+=text(960,559,"XBOX",36)+text(960,592,"CONTROLLER GUIDE",19,"#ff9b26")
    return body

def artwork(deck):
    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" font-family="Noto Sans">
    <defs>
    <linearGradient id="shell" x2="0%" y2="100%"><stop stop-color="#797f86"/><stop offset=".06" stop-color="#494f56"/><stop offset=".72" stop-color="#30353b"/><stop offset="1" stop-color="#191c22"/></linearGradient>
    <linearGradient id="grip"><stop stop-color="#17191e"/><stop offset=".13" stop-color="#424850"/><stop offset=".72" stop-color="#2e333a"/><stop offset="1" stop-color="#22262c"/></linearGradient>
    <linearGradient id="pad" x2="20%" y2="100%"><stop stop-color="#535960"/><stop offset="1" stop-color="#23262b"/></linearGradient>
    <linearGradient id="cup" x2="0%" y2="100%"><stop stop-color="#16191e"/><stop offset="1" stop-color="#44494f"/></linearGradient>
    <radialGradient id="key" cx=".43" cy=".24" r=".72"><stop stop-color="#495058"/><stop offset=".55" stop-color="#181b20"/><stop offset="1" stop-color="#08090b"/></radialGradient>
    <linearGradient id="screen" x2="90%" y2="100%"><stop stop-color="#26353f"/><stop offset=".8" stop-color="#101214"/></linearGradient>
    </defs><rect width="1920" height="1012" fill="#202123"/>
    <path d="M0 0H1920V114H1710L1648 52H272L210 114H0Z" fill="#2e3134"/>
    <path d="M0 695H1920V1012H0Z" fill="#191b1e"/>'''
    svg+=text(960,38,"HELP",30,"#bbc2c7")
    svg+=controls(deck)
    left,right=("L1","R1") if deck else ("LB","RB")
    # Each legend is aligned to its own leader or color-coded button badge.
    for side,items in enumerate((
        [("VIEW","Tips list"),("MENU","System menu"),("D-PAD","Move cursor"),
         ("RS","Scroll text"),(left,"Hold to skip"),(right,"Toggle skip")],
        [("A","Confirm / advance"),("B","Back / hide text"),("X","Auto mode"),
         ("Y","Backlog"),("B","Stop auto / skip"),(left+" "+right,"Switch page")])):
        for i,(name,desc) in enumerate(items):
            x=42+side*1436
            y=156+i*88
            color={"A":"#63ee98","B":"#ff7473","Y":"#ffd053","X":"#66cfff"}.get(name,"#ff981c")
            svg+=rect(x,y-40,400,65,14,"#0f1012","#4c4f53")
            if len(name)==1:
                svg+=circle(x+54,y-8,22,color,"none")+text(x+54,y+2,name,29,"#121417")
            else:
                svg+=text(x+54,y,name,22,color)
            svg+=text(x+109,y+2,desc,27,"white","start",600)
    svg+=rect(42,660,1836,3,1,"#ff9018")
    svg+=rect(724,630,472,63,30,"#101113","#ff9018",3)
    svg+=text(960,672,"HOLD VIEW  +  BUTTON",29,"#ffab3f")
    for i,(name,desc) in enumerate([("A","Hold to skip"),("B / Y","Hacking trigger"),("X","Toggle skip"),
                                     ("↑  ↓","Scroll Tips"),(left,"Fullscreen"),(right,"Screenshot"),
                                     ("MENU","Exit • hold 1.5 s")]):
        row=i//4
        x=54+(i%4)*457+row*220
        y=775+row*95
        svg+=rect(x,y-38,100,54,12,"#101113","#ff9018",2)
        svg+=text(x+50,y,name,25,"#ffab3f")
        svg+=text(x+119,y,desc,29,"white","start",600)
    svg+=text(960,967,"Tap View for Tips. Use the keyboard to open Help for the keyboard controls.",25,"#bec2c7","middle",500)
    return svg+"</svg>"

for name in ("deck","xbox"):
    png = subprocess.check_output(["rsvg-convert"],input=artwork(name=="deck").encode())
    (OUT/f"{name}.png").write_bytes(png)
    data = subprocess.check_output(["ffmpeg","-loglevel","error","-i","-","-pix_fmt","bgra","-f","rawvideo","-"],input=png)
    assert len(data)==W*H*4
    with (OUT/f"{name}.runs").open("wb") as out:
        for color, group in itertools.groupby(memoryview(data).cast("I")):
            out.write(struct.pack("<II",sum(1 for _ in group),color))

# A compact sheet of transparent sprites for the unused lower Config atlas.
# Native rings, animated focus and selection bar are drawn by the game.
def menu():
    parts = ['<svg xmlns="http://www.w3.org/2000/svg" width="1536" height="1056" font-family="Noto Sans">']
    for x, color in ((0,"#0084ff"), (100,"#ff0000")):
        parts.append(f'<g transform="translate({x} 0) rotate(-35 50 50)" fill="{color}">')
        parts.append(rect(11,19,78,53,6,"none",color,7))
        parts.append(rect(41,73,18,9,1,color)+rect(25,81,50,6,3,color)+"</g>")
    parts.append('<g font-style="italic">')
    def label(x,y,value,size,anchor="start",shade="#e6e6e6"):
        parts.append(text(x+2,y+3,value,size,"#111111",anchor))
        parts.append(text(x,y,value,size,shade,anchor))
    label(250,64,"Display",42)
    # The left labels stay fixed. Render the right side once per possible
    # value so the tab fade applies equally to text, arrows and controls.
    for y, title, enabled in ((100, "Screen Mode", True), (168, "Window Size", True),
                               (236, "Window Size", False)):
        shade = "#e6e6e6" if enabled else "#969696"
        label(261, y+44, title, 31, "end", shade)
        parts.append(rect(279, y+33, 132, 2, 1, shade))
        for end in (279, 411):
            parts.append(circle(end, y+34, 5, shade, "none"))

    def choice(x, y, width, title, selected, enabled=True):
        fill = "#ffffff24" if selected else "#ffffff31" if enabled else "#ffffff12"
        parts.append(rect(x+2, y+8, width-4, 52, 26, fill,
                          "#ebebeb" if selected else "none", 4))
        if selected:
            parts.append(f'<path d="M{x+18} {y+30}h9v-8l13 12-13 12v-8h-9z" fill="#eeeeee"/>')
        label(x+width/2+(10 if selected else 0), y+43, title, 27, "middle",
              "#ffffff" if selected else "#c9c9c9" if enabled else "#989898")

    for mode in range(2):
        for i, title in enumerate(("Fullscreen", "Windowed")):
            choice(440+i*306, 100+mode*68, 290, title, i==mode)
    for size in range(4):
        for i, title in enumerate(("1024 × 576", "1280 × 720", "1920 × 1080")):
            choice(i*262, 304+size*68, 248, title, size==i+1, size!=0)

    for i, hint in enumerate(("Choose Windowed to change the window size.",
                              "Changes apply immediately when you confirm.",
                              "Display settings applied and saved.",
                              "Could not apply the display settings.")):
        label(10, 615+i*48, hint, 26)
    label(462, 279, "Saved", 25)
    label(625, 279, "Pending", 25, shade="#ffcd95")
    parts.append('</g>')
    for style in range(3):
        for active in range(2):
            y=792+44*(style*2+active)
            kb=style==0
            keys = [("F6" if active and kb else "↑↓", "Select"),
                    (("Q E","LB RB","L1 R1")[style],"Page"),
                    ("F7" if kb and active else "A", "Apply" if active else "Confirm"),
                    (("F8" if active else "X") if kb else "B", "Back")]
            if active and not kb:
                keys.insert(1, ("←→", "Adjust"))
            if not active:
                keys.insert(2,("F2" if kb else "Y","Reset"))
                if kb:
                    keys.append(("F5","Display"))
            positions={4:[75,335,630,855],5:[10,210,455,660,902],6:[5,169,333,490,694,851]}
            if active and not kb:
                positions[5] = [10, 211, 420, 690, 901]
            for x,(key,desc) in zip(positions[len(keys)],keys):
                w=max(36,15*len(key)+12)
                if key in ("A","B","Y") and not kb:
                    parts.append(circle(x+18,y+22,17,{"A":"#62e995","B":"#ff7777","Y":"#ffd35b"}[key],"none"))
                else:
                    parts.append(rect(x,y+6,w,32,7,"#dadde0"))
                parts.append(text(x+w/2,y+30,key,22,"#11151a"))
                parts.append(text(x+w+9,y+31,desc,25,"#e1e1e1","start",600))
    return "".join(parts)+"</svg>"

png = subprocess.check_output(["rsvg-convert"],input=menu().encode())
(OUT/"display.png").write_bytes(png)
data = subprocess.check_output(["ffmpeg","-loglevel","error","-i","-","-pix_fmt","bgra","-f","rawvideo","-"],input=png)
assert len(data)==1536*1056*4
with (OUT/"display.runs").open("wb") as out:
    for color, group in itertools.groupby(memoryview(data).cast("I")):
        out.write(struct.pack("<II",sum(1 for _ in group),color))

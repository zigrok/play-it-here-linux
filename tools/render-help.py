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
        body = rect(506,258,908,356,82,"url(#shell)","#8c9298",4)
        body += rect(655,270,610,331,17,"#111418","#494e52",3)
        body += rect(676,289,568,292,6,"url(#screen)")
        for x in (547,1279):
            body += rect(x,436,94,94,16,"#1b1d20","#686d70",2)
            for k in range(4):
                body += rect(x+19+15*k,553,7,30,3,"#141617")
        body += text(960,425,"STEAM DECK",49) + text(960,473,"CONTROLLER GUIDE",23,"#ff9b26")
        sticks=[(623,350),(1297,350)]
        dpad=(550,352)
        face=(1370,352)
        view,menu=561,1359
        top=285
    else:
        body = ('<path fill="url(#shell)" stroke="#92979d" stroke-width="4" '
                'd="M790 225Q730 213 697 295C652 405 617 581 658 616Q702 657 752 588'
                'L821 496 Q960 475 1099 496L1168 588Q1218 657 1262 616C1303 581 1268 405 1223 295'
                'Q1190 213 1130 225Q960 241 790 225Z"/>')
        body += circle(960,293,34,"#0e1012")
        body += '<path d="M942 275Q964 286 981 312M978 275Q956 286 939 312" stroke="white" stroke-width="7" fill="none"/>'
        sticks=[(772,335),(1058,431)]
        dpad=(862,433)
        face=(1148,333)
        view,menu=902,1018
        top=345
    for x,y in sticks:
        body += circle(x,y,40,"#111417","#686e74")+circle(x,y,31,"#222629","#111",6)+circle(x,y,26,"#303337","#54595c",2)
    x,y=dpad
    body+=f'<path transform="translate({x},{y})" d="M-11-32H11V-11H32V11H11V32H-11V11H-32V-11H-11Z" stroke="#868b90" stroke-width="3" stroke-linejoin="round" fill="#111316"/>'
    x,y=face
    r=25 if deck else 43
    for dx,dy,letter,color in [(0,-r,"Y","#ffd053"),(r,0,"B","#ff7473"),(0,r,"A","#63ee98"),(-r,0,"X","#66cfff")]:
        body+=circle(x+dx,y+dy,16 if deck else 21,"#0d1013","#676d72",2)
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
    <linearGradient id="shell" x2="0%" y2="100%"><stop stop-color="#555b62"/><stop offset="1" stop-color="#202429"/></linearGradient>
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

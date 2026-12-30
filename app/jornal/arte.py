"""Desenhos do jornal: tudo em vetor, feito por código (de graça, sem IA de imagem). Cada cena é uma função (w, h) -> SVG."""
from __future__ import annotations

import math
import random
from html import escape
from functools import lru_cache
from pathlib import Path

from PIL import ImageFont

K='#09080d';BONE='#f0e7d8';RED='#d8202b';GOLD='#ffb23e'
W=1080
D=[];N=[0]
FONTES=Path(__file__).parent/'fontes'


@lru_cache(8)
def _font(n):
    return str(next(p for p in sorted(FONTES.glob('*.ttf')) if n in p.name))


def nid(): N[0]+=1;return f'k{N[0]}'
FAM={'Bangers':'Bangers','Anton':'Anton','Medium':'Barlow Condensed Medium','SemiBold':'Barlow Condensed SemiBold'}
def wid(t,n,s): return ImageFont.truetype(_font(n),200).getlength(t)*s/200
def wrap(t,n,s,w):
    o=[];c=''
    for p in t.split():
        k=(c+' '+p).strip()
        if wid(k,n,s)<=w or not c:c=k
        else:o.append(c);c=p
    return o+[c]
def T(x,y,t,s,n='Anton',c=BONE,a='start',ex=''):
    w={'Medium':500,'SemiBold':600}.get(n,400)
    return f'<text x="{x:.1f}" y="{y:.1f}" font-family="{FAM[n]}" font-weight="{w}" font-size="{s}" fill="{c}" text-anchor="{a}" {ex}>{escape(str(t),quote=False)}</text>'
def P(d,f=K,ex=''): return f'<path d="{d}" fill="{f}" {ex}/>'
def S(d,c,w=2,op=1): return f'<path d="{d}" fill="none" stroke="{c}" stroke-width="{w}" stroke-linecap="round" stroke-linejoin="round" opacity="{op}"/>'
def lin(stops,x2=0,y2=1):
    i=nid();D.append(f'<linearGradient id="{i}" x1="0" y1="0" x2="{x2}" y2="{y2}">'+''.join(f'<stop offset="{o}" stop-color="{c}" stop-opacity="{a}"/>' for o,c,a in stops)+'</linearGradient>');return f'url(#{i})'
def rad(stops,cx=.5,cy=.5,r=.5):
    i=nid();D.append(f'<radialGradient id="{i}" cx="{cx}" cy="{cy}" r="{r}">'+''.join(f'<stop offset="{o}" stop-color="{c}" stop-opacity="{a}"/>' for o,c,a in stops)+'</radialGradient>');return f'url(#{i})'
BLUR=(''.join(f'<filter id="b{n}" x="-.5" y="-.5" width="2" height="2"><feGaussianBlur stdDeviation="{n}"/></filter>' for n in(2,5,12,26)))
def R(x,y,w,h,f,ex=''): return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{f}" {ex}/>'
def glow(x,y,r,c,op=.9): return f'<circle cx="{x}" cy="{y}" r="{r}" fill="{rad([(0,c,op),(.4,c,op*.45),(1,c,0)])}"/>'
def lit(d,f,l=None,r=None,w=5,op=.95,det=''):
    """volume: forma escura com luz de recorte nos lados"""
    i=nid();D.append(f'<clipPath id="{i}"><path d="{d}"/></clipPath>')
    o=P(d,f)+f'<g clip-path="url(#{i})">'
    for c,sx in((l,1),(r,-1)):
        if c:
            o+=f'<path d="{d}" fill="none" stroke="{c}" stroke-width="{w*3.4:.1f}" opacity="{op*.32:.2f}" transform="translate({sx*w*.5:.1f} {w*.35:.1f})"/><path d="{d}" fill="none" stroke="{c}" stroke-width="{w}" opacity="{op}" transform="translate({sx*w*.42:.1f} {w*.3:.1f})"/>'
            o+=f'<path d="{d}" fill="none" stroke="{f if f[0]=="#" else "#17141d"}" stroke-width="{w*1.9:.1f}" transform="translate({-sx*w*1.15:.1f} {-w*.2:.1f})" opacity=".0"/>'
    return o+det+'</g>'+S(d,K,2.2)
def limb(x1,y1,x2,y2,a,b):
    an=math.atan2(y2-y1,x2-x1);s,c=math.sin(an),math.cos(an);p=lambda x,y,r,k:(x-s*r*k,y+c*r*k)
    A,B,E,F=p(x1,y1,a,1),p(x2,y2,b,1),p(x2,y2,b,-1),p(x1,y1,a,-1)
    mx,my=(x1*.62+x2*.38),(y1*.62+y2*.38);m=a*1.12;G,Q=p(mx,my,m,1),p(mx,my,m,-1)
    return f'M{A[0]:.1f} {A[1]:.1f}Q{G[0]:.1f} {G[1]:.1f} {B[0]:.1f} {B[1]:.1f}A{b} {b} 0 0 0 {E[0]:.1f} {E[1]:.1f}Q{Q[0]:.1f} {Q[1]:.1f} {F[0]:.1f} {F[1]:.1f}A{a} {a} 0 0 0 {A[0]:.1f} {A[1]:.1f}Z'
def smoke(n,x,y,w,h,c,seed,r=(50,130),op=.35,b=26):
    rd=random.Random(seed)
    return f'<g filter="url(#b{b})" opacity="{op}">'+''.join(f'<ellipse cx="{x+rd.random()*w:.0f}" cy="{y+rd.random()*h:.0f}" rx="{rd.uniform(*r):.0f}" ry="{rd.uniform(*r)*.5:.0f}" fill="{c}"/>' for _ in range(n))+'</g>'
def sparks(n,x,y,w,h,c,seed,m=3.2):
    """brasas: ponto de luz com um halo fraco, a maioria pequena"""
    rd=random.Random(seed);o=''
    for _ in range(n):
        a,b,r=x+rd.random()*w,y+rd.random()*h,.6+(rd.random()**3)*m*.85
        o+=f'<ellipse cx="{a:.0f}" cy="{b:.0f}" rx="{r:.1f}" ry="{r*.7:.1f}" fill="{c}" opacity="{rd.uniform(.55,1):.2f}" transform="rotate({rd.randint(-60,20)} {a:.0f} {b:.0f})"/>'
    return o
def tex(w,h,c,op,seed,f='.012 .05'):
    i=nid();D.append(f'<filter id="{i}" x="0" y="0" width="1" height="1"><feTurbulence type="fractalNoise" baseFrequency="{f}" numOctaves="4" seed="{seed}"/><feColorMatrix values="0 0 0 0 {int(c[1:3],16)/255:.2f}  0 0 0 0 {int(c[3:5],16)/255:.2f}  0 0 0 0 {int(c[5:7],16)/255:.2f}  0 0 0 3.2 -1.45"/></filter>')
    return f'<rect width="{w}" height="{h}" filter="url(#{i})" opacity="{op}"/>'
def castle(x,y,k,c):
    d='M-230 0V-120l-8 -8v-22h12v10h10v-10h12v10h10v-10h12v22l-8 8v34l34 -10v-104l-10 -10v-26h12v12h12v-12h14v12h12v-12h12v26l-10 10v46l30 -8v-120l-12 -12l34 -74l34 74l-12 12v128l26 8v-60l-10 -10v-24h12v11h11v-11h13v11h11v-11h12v24l-10 10v116l40 12v-52l-9 -9v-22h12v10h10v-10h12v10h10v-10h12v22l-9 9V0Z'
    o=f'<g transform="translate({x} {y}) scale({k})">'+P(d,c)
    for a,b in((-196,-90),(-118,-150),(-20,-210),(-20,-150),(74,-130),(180,-70)): o+=R(a,b,5,14,GOLD,'opacity=".85"')
    return o+'</g>'
def flag(x,y,h,c,s=1,l=GOLD,rot=0):
    return f'<g transform="translate({x} {y}) rotate({rot}) scale({s} 1)">'+R(-3,-h,6,h,K)+lit(f'M2 {-h+4}C30 {-h-16} 56 {-h+18} 96 {-h-2}C90 {-h+22} 104 {-h+40} 92 {-h+58}C60 {-h+74} 34 {-h+44} 2 {-h+66}Z',c,None,l,3,.8)+'</g>'
def sword(tr,L,c1='#23202b',l=GOLD,r='#fff',blood=False):
    b=lit(f'M-7 0L-6 {-L+22}L0 {-L}L6 {-L+22}L7 0Z',lin([(0,'#f7efe2',1),(.45,'#8d8796',1),(1,'#33303c',1)]),l,None,2)+S(f'M0 -4V{-L+26}',K,1.6,.7)
    return f'<g transform="{tr}">{b}{lit("M-34 -4Q0 6 34 -4L38 4Q0 16 -38 4Z","#2c2833",l,l,2)}{R(-4.5,8,9,34,"#1b1720")}<circle cy="47" r="7.5" fill="#2c2833" stroke="{l}" stroke-width="1.6"/></g>'
STEEL=lambda:lin([(0,'#6a6375',1),(.32,'#3a3543',1),(.7,'#1f1b26',1),(1,'#100e15',1)])
def helm(l,r,slit,horn=True,plume=None):
    o=''
    if plume: o+=lit('M-2 -44C-8 -92 -66 -98 -108 -70C-84 -74 -78 -62 -96 -44C-66 -56 -44 -44 -30 -18Z',plume,GOLD,None,3)
    if horn:
        for k in(-1,1): o+=lit(f'M{k*26} -26C{k*52} -30 {k*66} -52 {k*60} -92C{k*84} -58 {k*76} -14 {k*30} -6Z','#2b2630',l if k<0 else None,r if k>0 else None,3)
    o+=lit('M-31 -30Q-26 -50 0 -52Q26 -50 31 -30L33 14L17 40L0 48L-17 40L-33 14Z',STEEL(),l,r,4)
    o+=P('M-26 -6L-4 0V8L-25 3ZM26 -6L4 0V8L25 3Z',K)+(f'<g filter="url(#b2)">{P("M-22 -2L-7 2V5L-22 1ZM22 -2L7 2V5L22 1Z",slit)}</g>'+P('M-20 -1L-8 2.4V4L-20 1ZM20 -1L8 2.4V4L20 1Z','#fff5d8') if slit else '')
    o+=S('M0 -50V44M-31 -10L0 -4L31 -10',K,2.4)+S('M-1.5 -48V-8',l or '#fff',1.2,.6)+''.join(f'<circle cx="{x}" cy="{y}" r="1.7" fill="{K}"/>' for x,y in((8,18),(15,16),(8,26),(15,24),(-8,18),(-15,16),(-8,26),(-15,24)))
    return o
def knight():
    l,r=GOLD,'#ff5a36';o=''
    o+=lit('M-40 -352C-120 -338 -180 -280 -318 -292C-286 -254 -306 -226 -376 -214C-296 -198 -282 -150 -334 -98C-250 -128 -196 -92 -150 -40C-120 -74 -70 -60 -40 -30L66 -40C96 -120 92 -260 62 -352Z',lin([(0,'#a3141d',1),(.6,'#5c0a12',1),(1,'#27050a',1)]),GOLD,None,4,.9,S('M-46 -330C-120 -290 -200 -240 -330 -236M-44 -300C-110 -230 -190 -180 -300 -130M-40 -260C-80 -170 -120 -110 -150 -56',K,5,.45)+S('M-50 -316C-126 -268 -196 -224 -320 -222M-44 -280C-110 -206 -180 -160 -290 -122','#ff6a4d',2,.55))
    for s,hx,kx,ky,ax in((1,24,56,-108,78),(-1,-24,-54,-112,-66)):
        o+=lit(limb(hx,-200,kx,ky,28,18),STEEL(),l if s<0 else None,r if s>0 else l,3,.95,S(f'M{hx-30} -168L{hx+34} -160M{hx-26+s*10} -146L{hx+34+s*10} -138',K,2.4))+lit(f'M{kx-17} {ky}C{kx-24} {ky+36} {ax-18} -52 {ax-13} -14H{ax+13}C{ax+18} -52 {kx+24} {ky+36} {kx+17} {ky}Z',STEEL(),l if s<0 else None,r if s>0 else l,3,.95,S(f'M{(kx+ax)/2} {ky+14}L{ax} -20',K,2))
        o+=lit(f'M{kx-20} {ky-14}Q{kx} {ky-32} {kx+20} {ky-14}L{kx+15} {ky+16}Q{kx} {ky+28} {kx-15} {ky+16}Z',STEEL(),l,r,3)+S(f'M{kx} {ky-24}V{ky+20}',K,2)
        o+=lit(f'M{ax-14} -28H{ax+14}L{ax+s*20} -14Q{ax+s*40} -8 {ax+s*52} 6H{ax-s*18}L{ax-s*16} -10Z',STEEL(),l,r,2.6,.95,S(f'M{ax+s*12} -16L{ax+s*6} 5M{ax+s*24} -11L{ax+s*20} 5M{ax+s*36} -5L{ax+s*33} 5',K,2))
    o+=lit('M-48 -238H48L64 -158L34 -146L22 -190H-22L-34 -146L-64 -158Z',STEEL(),l,r,4,.95,S('M-50 -214H50M-56 -188H56',K,2.4))
    o+=lit('M-21 -232H21C30 -180 14 -150 26 -96C8 -106 -8 -92 -24 -104C-14 -150 -32 -180 -21 -232Z','#8f121b',GOLD,None,3)
    o+=''.join(S(f'M-44 {-246+q*7}q5.5 6 11 0'+'t11 0'*7,'#8d8698',1.1,.5) for q in range(3))+lit('M-46 -232Q-52 -270 -66 -316Q-40 -356 0 -356Q40 -356 66 -316Q52 -270 46 -232Q0 -216 -46 -232Z',STEEL(),l,r,5,.95,S('M0 -350V-226M-58 -300Q-30 -276 0 -284Q30 -276 58 -300M-50 -262Q0 -240 50 -262',K,3)+S('M-54 -304Q-30 -282 -3 -289M4 -289Q30 -282 54 -304','#ffd79a',1.8,.8)+S('M-40 -340Q-50 -320 -46 -306',"#fff",3,.35))
    o+=lit('M-48 -244Q0 -226 48 -244V-228Q0 -210 -48 -228Z','#3a1a16',l,r,2)+f'<circle cy="-231" r="10" fill="#c98a2c" stroke="{K}" stroke-width="2"/>'
    cop=lambda x,y,a,ll,rr:f'<g transform="translate({x} {y}) rotate({a})">'+lit('M-19 -13Q0 -25 19 -13L25 0L19 13Q0 25 -19 13L-25 0Z',STEEL(),ll,rr,2.6)+S('M-15 0H15',K,2)+'</g>'
    o+=lit(limb(-72,-326,-110,-258,21,15),STEEL(),l,None,3)+lit(limb(-111,-256,-94,-198,17,12),STEEL(),l,None,3,.95,S('M-122 -232L-92 -226M-118 -214L-90 -210',K,2.4))+cop(-112,-257,-24,l,None)
    o+=lit('M-112 -206L-76 -204L-80 -188H-108Z',STEEL(),l,None,2.4)+lit('M-107 -190H-80L-74 -172Q-72 -158 -82 -154Q-98 -150 -106 -160Q-112 -174 -107 -190Z',STEEL(),l,None,2.4,.95,S('M-100 -156V-172M-92 -154V-172M-84 -156V-172',K,2))
    o+=sword('translate(132 -470) rotate(14)',250)
    o+=lit(limb(72,-328,128,-378,21,15),STEEL(),l,r,3)+lit(limb(130,-380,131,-440,17,12),STEEL(),l,r,3,.95,S('M114 -408H148M116 -424H146',K,2.4))+cop(130,-380,64,l,r)
    o+=lit('M110 -436H152L147 -452H115Z',STEEL(),l,r,2.4)+lit('M115 -454L114 -474Q120 -488 133 -488Q148 -486 149 -472L147 -454Z',STEEL(),l,r,2.4,.95,S('M116 -478H148M115 -470H149M115 -462H148',K,2))
    for s in(-1,1):
        o+=''.join(lit(f'M{s*34} {-352+q*15}Q{s*76} {-378+q*13} {s*(104-q*3)} {-326+q*16}Q{s*(80-q*2)} {-302+q*15} {s*46} {-318+q*13}Z',STEEL(),l if s<0 else GOLD,r if s>0 else None,3) for q in(2,1,0))
    o+=lit('M-26 -366H26L34 -340Q0 -326 -34 -340Z',STEEL(),l,r,3)+f'<g transform="translate(0 -404)">{helm(l,r,"#ff3b1f",True,"#b3161f")}</g>'
    return o
def kneel():
    l,r='#5f8dff','#ff8a4a';bl=lambda:lin([(0,'#2f4a8f',1),(.6,'#182650',1),(1,'#0b1026',1)])
    o=lit('M6 -196C70 -206 124 -160 150 -88C158 -58 190 -36 206 6L150 -8L128 10L96 -10L60 6L40 -60Z',lin([(0,'#23418f',1),(1,'#0a1233',1)]),l,r,3,.8,S('M40 -170C90 -140 110 -80 124 -10M70 -180C120 -140 146 -70 170 -8',K,4,.5))
    o+=lit(limb(66,-72,104,-14,25,18),bl(),l,r,3)+lit(limb(104,-12,168,-10,16,11),bl(),l,r,3)
    o+=lit('M88 -64Q104 -110 70 -168Q40 -206 -4 -186Q-26 -160 -4 -122Q10 -84 30 -56Z',bl(),l,r,4,.95,S('M-10 -150Q30 -160 70 -130M4 -112Q40 -120 84 -96',K,3))
    o+=lit(limb(58,-70,-18,-82,24,18),bl(),l,None,3)+lit(limb(-18,-80,-12,-14,17,12),bl(),l,None,3)+lit('M-26 -26H4L6 4H-44Q-42 -10 -26 -14Z',bl(),l,None,3)
    o+=sword('translate(-74 -128) rotate(180)',136,l=l)
    o+=lit(limb(0,-160,-40,-118,17,13),bl(),l,None,3)+lit(limb(-40,-118,-74,-150,13,10),bl(),l,None,3)+lit('M-88 -164H-60V-140H-88Z',bl(),l,None,2)
    o+=lit('M-22 -176Q14 -214 50 -176Q50 -150 20 -148Q-14 -150 -22 -176Z',bl(),l,r,3)
    return o+f'<g transform="translate(-34 -196) rotate(-34) scale(.92)">{helm(l,r,None,True)}</g>'
def body(x,y,k,rot,c='#141b33',l='#4a6fd6'):
    return f'<g transform="translate({x} {y}) rotate({rot}) scale({k})">'+lit(limb(0,0,70,8,22,16),c,l,GOLD,3,.7)+lit(limb(70,8,130,-6,15,9),c,l,GOLD,3,.7)+lit(limb(-6,0,-60,16,14,9),c,l,GOLD,3,.7)+lit('M-20 -26Q10 -34 40 -20V22Q8 30 -20 20Z',c,l,GOLD,3,.7)+lit('M-52 -20Q-30 -38 -16 -16Q-14 10 -36 14Q-56 6 -52 -20Z',c,l,GOLD,3,.7)+'</g>'
def shield(x,y,k,rot,c,l): return f'<g transform="translate({x} {y}) rotate({rot}) scale({k})">'+lit('M-36 -46Q0 -58 36 -46Q40 14 0 54Q-40 14 -36 -46Z',c,l,GOLD,4,.9,S('M0 -54V54M-38 -8H38',K,4,.7)+S('M-20 -50L6 -14L-8 6L14 40',K,3))+'</g>'
def hero(limpo=False):
    h=1050
    o=R(0,0,W,h,lin([(0,'#12070b',1),(.35,'#5a0d14',1),(.62,'#c4331c',1),(.8,'#ff9a3c',1),(1,'#1a070a',1)]))
    o+=glow(560,520,620,'#ff7a2a',.8)+f'<circle cx="560" cy="500" r="292" fill="{lin([(0,"#fff0c2",1),(.45,"#ffb347",1),(1,"#e8401f",1)])}"/>'+tex(W,h,'#2a060c',.5,7,'.006 .035')
    o+=f'<g opacity=".62">{castle(170,770,1.05,"#6b1218")}{castle(930,760,.95,"#6b1218")}</g>'+smoke(16,-40,680,1160,110,'#ff9d55',3,op=.5)
    o+=''.join(S(f'M{x} {y}q{8*k} {-10*k} {16*k} 0q{8*k} {-10*k} {16*k} 0',K,3*k) for x,y,k in((250,330,1),(300,300,.8),(216,372,.7),(836,410,1),(884,384,.7),(790,372,.6)))
    # linha de exército ao fundo
    rd=random.Random(8);a=''
    for x in range(-10,1100,17):
        y=806+20*math.sin(x/90)+rd.uniform(-5,5)-34*abs(x-540)/540
        a+=P(f'M{x-9} {y+70:.0f}V{y+16:.0f}Q{x} {y+2:.0f} {x+9} {y+16:.0f}V{y+70:.0f}Z','#3a0a10')+f'<circle cx="{x}" cy="{y:.0f}" r="6.5" fill="#3a0a10"/>'+(S(f'M{x+8} {y+20:.0f}l{rd.uniform(-5,7):.0f} {-rd.uniform(56,96):.0f}','#3a0a10',2.6) if rd.random()<.55 else '')
    o+=a+P('M-20 832H1100V1000H-20Z','#3a0a10')+''.join(flag(x,y,q,'#7c0f17',s) for x,y,q,s in((120,800,150,.7),(296,812,120,-.6),(780,812,128,.62),(980,790,160,-.75)))+smoke(14,-60,820,1200,60,'#b5331c',11,op=.55)
    # monte
    o+=P('M-20 1060V930Q120 902 230 884T430 826Q540 796 650 824T860 890T1100 934V1060Z','#0f0a10')+S('M-20 930Q120 902 230 884T430 826Q540 796 650 824T860 890T1100 934','#ff8a3a',3,.75)
    o+=sword('translate(300 800) rotate(168)',120)+sword('translate(196 850) rotate(196)',110)+sword('translate(742 792) rotate(190)',112)+flag(836,900,150,'#24408c',.8,'#7fa2ff',14)
    o+=body(420,856,1,-10)+body(640,858,1.05,14)+body(250,908,1.1,8)+shield(352,878,.8,-28,'#1c2f6e','#6f97ff')+shield(716,880,.75,34,'#1c2f6e','#6f97ff')
    o+=f'<g transform="translate(546 836) scale(1.12)">{knight()}</g>'
    o+=smoke(10,300,820,520,60,'#ff8c42',21,(30,80),.42,12)
    o+=f'<g transform="translate(872 902) scale(1.12)">{kneel()}</g>'
    o+=smoke(12,-60,940,1200,60,'#2a0a10',5,op=.8)+sparks(150,0,120,W,860,'#ffd27a',4)+sparks(40,0,300,W,680,'#ff5a2a',14,3.4)
    if limpo: return o
    o+=R(0,0,W,330,lin([(0,K,.96),(.5,K,.55),(1,K,0)]))+R(0,800,W,250,lin([(0,K,0),(.4,K,.9),(1,K,1)]))
    return o


# ---------------------------------------------------------------- silhuetas
def sil(parts,l=None,r=None,f=K,w=3.2,dy=-1.6):
    """corpo inteiro como uma forma só, com a luz desenhando apenas a borda (sem emenda entre braço e tronco)"""
    c=''.join(f'<path d="{d}"/>' for d in parts);o=''
    if r: o+=f'<g fill="{r}" transform="translate({w} {dy})">{c}</g>'
    if l: o+=f'<g fill="{l}" transform="translate({-w} {dy})">{c}</g>'
    return o+f'<g fill="{f}">{c}</g>'
def oval(x,y,a,b=None):
    b=b or a;return f'M{x-a:.1f} {y:.1f}a{a} {b} 0 1 0 {2*a} 0a{a} {b} 0 1 0 {-2*a} 0Z'
def man(p,k=1.0,cape=None):
    """corpo em proporção real a partir das juntas: cabeça, ombros, quadril, cotovelos, mãos, joelhos, pés"""
    (hx,hy),(s1x,s1y),(s2x,s2y),(q1x,q1y),(q2x,q2y)=p['h'],p['s1'],p['s2'],p['q1'],p['q2']
    o=[cape] if cape else []
    nx,ny=(s1x+s2x)/2,(s1y+s2y)/2
    o+=[oval(hx,hy,8.6*k,10.8*k),limb(hx,hy+6*k,nx,ny+2*k,4.8*k,7*k)]
    o+=[f'M{s1x-3*k:.1f} {s1y-4*k:.1f}Q{nx:.1f} {ny-9*k:.1f} {s2x+3*k:.1f} {s2y-4*k:.1f}Q{s2x+6*k:.1f} {s2y+12*k:.1f} {(s2x*.35+q2x*.65)+3*k:.1f} {(s2y*.35+q2y*.65):.1f}L{q2x+7*k:.1f} {q2y+5*k:.1f}H{q1x-7*k:.1f}L{(s1x*.35+q1x*.65)-3*k:.1f} {(s1y*.35+q1y*.65):.1f}Q{s1x-6*k:.1f} {s1y+12*k:.1f} {s1x-3*k:.1f} {s1y-4*k:.1f}Z']
    for s,e,h in(('s1','e1','m1'),('s2','e2','m2')):
        (a,b),(c,d),(g,i)=p[s],p[e],p[h];o+=[limb(a,b,c,d,7.4*k,5*k),limb(c,d,g,i,5.4*k,3.4*k),oval(g,i,4.6*k,5*k)]
    for s,e,h in(('q1','j1','p1'),('q2','j2','p2')):
        (a,b),(c,d),(g,i)=p[s],p[e],p[h];o+=[limb(a,b,c,d,10.5*k,6.8*k),limb(c,d,g,i,7.4*k,4*k)]
        t=1 if p.get('v'+h[1],1)>0 else -1;o+=[f'M{g-5*k*t:.1f} {i-4*k:.1f}L{g+4*k*t:.1f} {i-5*k:.1f}Q{g+15*k*t:.1f} {i+3*k:.1f} {g+17*k*t:.1f} {i+7*k:.1f}H{g-6*k*t:.1f}Z']
    return o
def bg(w,h,stops): return R(-60,-60,w+120,h+120,lin(stops))
def ground(y,c,edge,a=0): return P(f'M-60 {y}Q120 {y-22+a} 270 {y-4}T600 {y-12}V500H-60Z',c)+S(f'M-60 {y}Q120 {y-22+a} 270 {y-4}T600 {y-12}',edge,2.4,.75)


# ---------------------------------------------------------------- cenas (base 520 x 300; o que importa fica acima de y=250)
def c_servidor(w,h):
    c='#39e0c8';o=bg(w,h,[(0,'#04191c',1),(1,'#020a0d',1)])+glow(230,110,340,'#1fb8a6',.75)
    for a,b,p,q in((52,18,176,116),(238,18,176,116)):
        o+=R(a-5,b-5,p+10,q+10,'#020507')+R(a,b,p,q,lin([(0,'#0c4a48',1),(1,'#0a2f33',1)]))
        rd=random.Random(a);o+=''.join(S(f'M{a+12} {b+16+k*13}h{rd.uniform(30,p-34):.0f}',c,2.6,.6) for k in range(8))
    o+=R(238,18,176,116,lin([(0,'#a3131b',1),(1,'#5a080d',1)]))+T(326,70,'SERVIDOR',35,'Anton','#ffd9d0','middle')+T(326,114,'CAIU',40,'Anton','#fff','middle')
    o+=R(440,30,86,250,'#070a0e')+''.join(R(448,40+k*26,70,19,'#121920')+f'<circle cx="457" cy="{49.5+k*26}" r="2.8" fill="{RED}"/>'+S(f'M468 {49.5+k*26}h40','#26333d',2.6) for k in range(8))+glow(482,56,170,'#ff6a1f',.95)
    for d,f in(('M440 124C414 64 456 44 448 -16C482 8 474 38 492 18C504 -2 498 -26 514 -42C520 0 552 24 534 74C530 104 516 118 504 126Z','#ff5a1f'),('M460 124C444 88 470 70 468 38C490 60 488 74 500 62C512 84 516 104 500 126Z','#ffc04a'),('M474 124C466 104 480 96 480 80C494 94 496 108 490 126Z','#fff2c0')): o+=f'<g filter="url(#b2)">{P(d,f)}</g>'
    o+=P('M-60 500V222H600V500Z','#04070a')+S('M-60 222H600',c,1.8,.6)
    o+=sil(['M104 340C104 252 144 218 196 206Q231 216 266 206C318 218 358 252 358 340Z',limb(134,268,106,184,25,17),limb(328,268,356,184,25,17)],c,'#ff8a3a','#05070b',3)
    sk=lin([(0,'#c08a6a',1),(.5,'#7f5340',1),(1,'#2a1814',1)])
    o+=P('M210 178H252V216Q231 230 210 216Z','#3d251d')+P('M183 118C168 112 166 142 184 150ZM279 118C294 112 296 142 278 150Z','#5e3b2d')
    o+=lit('M182 134C178 86 204 62 231 62C258 62 284 86 280 134C278 168 256 192 231 192C206 192 184 168 182 134Z',sk,c,'#ff9a4a',3,.8,P('M182 134Q176 172 202 188L190 204L166 150ZM280 134Q286 172 260 188L272 204L296 150Z','#140b0b')+'<g filter="url(#b5)"><ellipse cx="232" cy="80" rx="30" ry="10" fill="#d8fff6" opacity=".7"/></g>'+S('M206 178Q231 191 256 178M212 186Q231 195 250 186','#2c1a16',2.4,.7))
    for m,cl in((1,c),(-1,'#ff9a4a')):
        o+=f'<g transform="translate(231 0) scale({m} 1)">'+sil([limb(-122,186,-56,116,15,9.5)],cl,None,sk,2.6)+lit('M-64 116Q-66 96 -48 90L-16 76Q-7 76 -9 84L-28 95L-7 89Q3 92 -5 100L-25 106L-8 104Q0 109 -9 115L-29 120Q-48 136 -64 116Z',sk,cl,None,1.8,.8,S('M-30 95L-46 101M-26 106L-44 109M-30 119L-44 117','#2c1a16',1.6,.8))+'</g>'
    return o+sparks(60,320,-20,220,230,'#ffb84a',6)
def c_deserto(w,h):
    o=bg(w,h,[(0,'#3a1a4a',1),(.35,'#c2502f',1),(.62,'#ffb24a',1),(1,'#6b2c14',1)])+glow(110,140,230,'#fff0b8',.9)+f'<circle cx="110" cy="146" r="44" fill="#fff3cd"/>'+tex(w+60,h,'#5a1c2a',.4,9,'.006 .03')
    o+=P('M300 -60H640V270H286L296 180L282 110L302 40Z','#25101a')+S('M300 -60L302 40L282 110L296 180L286 262','#ffb35a',3,.9)
    rd=random.Random(3)
    for r in range(10):
        for c in range(6): x=304+c*62+(31 if r%2 else 0);y=-60+r*34;o+=R(x,y,58,31,rd.choice(['#2e141d','#34171f','#29111a']))+S(f'M{x} {y}h58','#6b3326',1.2,.7)
    o+=S('M366 176l22 -28 -8 -34 26 -20M384 150l34 12 16 30','#0c0407',4)+P('M-60 236Q100 204 260 232T640 220V500H-60Z','#321210')+S('M-60 236Q100 204 260 232T640 220','#ffa64d',2.4,.9)
    p=dict(h=(186,84),s1=(168,108),s2=(204,106),q1=(168,166),q2=(188,164),e1=(140,128),m1=(152,152),e2=(238,104),m2=(272,112),j1=(142,196),p1=(116,238),j2=(224,194),p2=(222,240),v1=1,v2=1)
    o+=sil(man(p,1.18,'M176 100C140 106 96 142 40 136C66 154 60 172 34 190C84 190 128 200 156 214C166 176 184 140 196 108Z'),'#ffcf7a',None,'#0c0508',3)
    o+=sword('translate(272 114) rotate(60)',104,l='#ffcf7a')+glow(374,166,60,'#fff3c0',1)+''.join(S(f'M374 166l{q*math.cos(a):.0f} {q*math.sin(a):.0f}','#fff8dc',1.8) for a,q in((-2.7,40),(-2.1,54),(-1.4,38),(-.6,30),(1.9,34),(2.6,50),(3.0,30)))
    return o+sparks(50,300,70,160,150,'#ffe9a0',5)+smoke(5,40,226,300,20,'#ffb060',4,(30,60),.4,12)
def c_praia(w,h):
    o=bg(w,h,[(0,'#1b1446',1),(.3,'#8a2a6e',1),(.5,'#ff7a4a',1),(.555,'#ffd28a',1),(.56,'#7a2b5c',1),(1,'#170a22',1)])
    y0=h*.56-60*.12+0;y0=(h+120)*.557-60
    o+=glow(176,y0-10,240,'#ffcf7a',.95)+P(f'M96 {y0}A80 80 0 0 1 256 {y0}Z',lin([(0,'#fff6d0',1),(1,'#ff9a4a',1)]));rd=random.Random(5)
    for k in range(18): y=y0+5+k*5.4;ww=rd.uniform(20,90)*(1+k/14);o+=S(f'M{176-ww/2+rd.uniform(-20,20):.0f} {y:.0f}h{ww:.0f}','#ffd79a',2.2,.8-k*.035)
    o+=P('M-60 262Q160 238 330 256T640 244V500H-60Z','#0e0611')+S('M-60 262Q160 238 330 256T640 244','#ff9d6a',2.2,.8)
    pal=['M440 262C450 196 436 128 408 66L418 62C454 126 468 196 462 262Z']+['M414 64C374 26 324 30 290 62C330 50 374 54 414 66Z','M414 64C390 16 344 -6 300 2C344 14 384 36 414 66Z','M414 64C424 16 464 -8 514 0C472 16 438 36 414 66Z','M414 64C460 40 502 56 528 96C490 74 454 68 414 68Z','M414 64C394 84 374 106 370 142C392 114 408 92 418 66Z','M414 64C440 84 462 110 468 146C446 116 428 92 412 68Z']
    o+=sil(pal,'#ffb27a',None,'#0b050f',2)
    p=dict(h=(300,78),s1=(281,104),s2=(319,102),q1=(287,164),q2=(311,164),e1=(262,134),m1=(276,160),e2=(344,82),m2=(346,46),j1=(284,204),p1=(280,246),j2=(320,204),p2=(326,246),v1=-1,v2=1)
    o+=sil(man(p,1.16),'#ffd08a',None,'#0c0510',3)+P('M279 156H319L324 194H303L299 178L295 194H274Z','#d62a73')+S('M280 158H318','#ff9ac4',1.8)+R(337,18,19,32,K,'rx="3"')+R(339.5,21,14,26,'#d5f1ff')+glow(346,34,56,'#bfe9ff',.7)
    return o
def c_removido(w,h):
    """alguém voando porta afora, depois de um chute"""
    o=bg(w,h,[(0,'#07080f',1),(1,'#0d0a12',1)])
    rd=random.Random(2)
    for r in range(12):
        for c in range(-2,9): o+=R(c*78+(39 if r%2 else 0),-60+r*34,75,31,rd.choice(['#10131d','#141824','#0e111a']))
    o+=glow(150,130,330,'#ff8a2a',.85)+P('M72 262V96Q72 20 150 20Q228 20 228 96V262Z','#05050a')+P('M86 262V100Q86 34 150 34Q214 34 214 100V262Z',lin([(0,'#ff9a3a',1),(.6,'#ffd98a',1),(1,'#fff3cf',1)]))
    o+=P('M86 258H214L520 420H60Z',lin([(0,'#ffcf7a',.75),(1,'#ff8a2a',.04)]))
    o+=sil(['M96 132L150 118L206 150L248 152L250 162L232 178L198 176L150 152L100 160Z'],None,'#fff0c0','#07060a',2.4)
    p=dict(h=(404,70),s1=(378,84),s2=(396,104),q1=(330,122),q2=(342,140),e1=(398,50),m1=(430,30),e2=(430,118),m2=(462,104),j1=(296,102),p1=(268,72),j2=(304,160),p2=(262,168),v1=-1,v2=-1)
    o+=sil(man(p,1.2),'#ffb45a',None,'#07060a',3.2)
    o+=''.join(S(f'M{a} {b}h-{c}','#ffd79a',2,.5) for a,b,c in((250,96,40),(246,134,56),(254,196,38),(330,206,60),(352,60,30)))
    return o+sparks(34,200,40,260,190,'#ffc860',8)
def c_saida(w,h):
    """capuz indo embora pelo portão"""
    o=bg(w,h,[(0,'#0a0c14',1),(1,'#07080e',1)]);rd=random.Random(2)
    for r in range(12):
        for c in range(-2,9): o+=R(c*78+(39 if r%2 else 0),-60+r*34,75,31,rd.choice(['#12151f','#161a26','#0f121b']))
    o+=glow(260,140,320,'#8fb4ff',.6)+P('M156 262V100Q156 -10 260 -10Q364 -10 364 100V262Z','#05060b')+P('M174 262V104Q174 10 260 10Q346 10 346 104V262Z',lin([(0,'#7da6f5',1),(.6,'#dbe8ff',1),(1,'#fff',1)]))+f'<g opacity=".55">{castle(306,250,.5,"#86a4de")}</g>'
    o+=P('M174 258H346L500 420H20Z',lin([(0,'#cfe0ff',.8),(1,'#4a6cb0',.06)]))+P('M240 256H284L350 420H172Z','#05060b','opacity=".75"')
    o+=sil(['M260 52C238 54 232 78 236 98C216 108 212 130 208 160C202 196 200 226 196 246Q214 238 226 246Q240 234 256 246Q272 234 290 246Q306 238 322 246C316 214 312 180 308 150C306 126 300 108 284 98C288 74 282 54 260 52Z',limb(248,236,244,260,8,6),limb(274,236,280,258,8,6)],'#eef4ff','#eef4ff','#07080e',2.4)
    o+=P('M242 62Q260 50 278 62Q272 84 260 98Q248 84 242 62Z','#11141f','opacity=".9"')
    for x in(100,420): o+=R(x-3,104,6,40,'#1c1510')+f'<g filter="url(#b2)">{P(f"M{x-10} 106Q{x-15} 82 {x} 58Q{x+15} 84 {x+10} 106Z","#ff8a2a")}{P(f"M{x-5} 105Q{x-6} 90 {x} 78Q{x+7} 92 {x+5} 105Z","#ffe08a")}</g>'+glow(x,92,100,'#ff8a2a',.6)
    return o
def c_x1(w,h):
    """duelo na ponta do penhasco, lua atrás"""
    o=bg(w,h,[(0,'#050b1e',1),(.5,'#163a63',1),(.8,'#5e93b0',1),(1,'#0a1420',1)])+glow(260,120,330,'#bfe4ff',.7)+f'<circle cx="260" cy="118" r="104" fill="{lin([(0,"#ffffff",1),(1,"#a9d3ea",1)])}"/>'+tex(w+60,h,'#0a1c38',.5,12,'.005 .03')
    o+=smoke(8,-40,214,620,40,'#7fb0cc',3,op=.5)+P('M-60 238L70 226L178 236L342 236L452 226L620 240V500H-60Z','#060a12')+S('M-60 238L70 226L178 236L342 236L452 226L620 240','#8fd0f0',2,.7)
    a=dict(h=(150,96),s1=(132,120),s2=(166,116),q1=(130,172),q2=(150,170),e1=(116,146),m1=(140,160),e2=(196,112),m2=(222,96),j1=(104,202),p1=(84,236),j2=(182,198),p2=(186,236),v1=1,v2=1)
    f=lambda x:520-x;b={k:(f(v[0]),v[1]-(4 if k in('h','s1','s2') else 0)) if isinstance(v,tuple) else -v for k,v in a.items()}
    o+=sil(man(a,1.16,'M140 112C108 120 76 156 30 150C52 166 44 186 24 200C66 200 100 208 124 218C134 184 150 146 160 118Z'),None,'#dff3ff','#04060c',3)+sil(man(b,1.16,'M380 108C412 116 444 152 490 146C468 162 476 182 496 196C454 196 420 204 396 214C386 180 370 142 360 114Z'),'#dff3ff',None,'#04060c',3)
    o+=sword('translate(222 98) rotate(42)',118,l='#bfe4ff')+sword('translate(298 94) rotate(-42)',118,l='#bfe4ff')+glow(260,54,80,'#fff',1)+''.join(S(f'M260 54l{q*math.cos(t):.0f} {q*math.sin(t):.0f}','#fff',1.8) for t,q in((-2.9,60),(-2.2,44),(-1.5,58),(-.8,44),(-.2,62),(.6,36),(2.5,38)))
    return o+sparks(60,180,-10,170,130,'#fff1c4',5)
def c_dinheiro(w,h):
    """baú aberto transbordando ouro"""
    o=bg(w,h,[(0,'#120a04',1),(1,'#060302',1)])+glow(260,130,360,'#ffb52e',.9)+''.join(P(f'M260 150L{260+700*math.cos(a-.045):.0f} {150+700*math.sin(a-.045):.0f}L{260+700*math.cos(a+.045):.0f} {150+700*math.sin(a+.045):.0f}Z','#ffd36a','opacity=".13"') for a in[-math.pi*q/9 for q in range(1,9)])
    o+=ground(248,'#0b0603','#ffb23e')
    o+=lit('M128 118Q134 34 260 32Q386 34 392 118L376 128Q368 62 260 60Q152 62 144 128Z',lin([(0,'#6b3f1c',1),(1,'#2a1508',1)]),GOLD,GOLD,3)+lit('M150 126Q156 66 260 64Q364 66 370 126Z','#1a0d05',None,None,2)
    rd=random.Random(4);cs=[(260+(rd.random()+rd.random()-1)*118,136-rd.random()*36) for _ in range(90)]
    for x,y in sorted(cs,key=lambda q:q[1]): y+=abs(x-260)*.16;o+=f'<ellipse cx="{x:.0f}" cy="{y+3:.0f}" rx="13" ry="6.5" fill="#7a4a0c"/><ellipse cx="{x:.0f}" cy="{y:.0f}" rx="13" ry="6.5" fill="{rd.choice(["#ffd25a","#f5b52e","#ffe79a"])}" stroke="#8a560f" stroke-width="1.2"/>'
    o+=lit('M134 146H386L374 244H146Z',lin([(0,'#7a4920',1),(1,'#2b1608',1)]),GOLD,GOLD,3,.9,S('M140 178H380M144 210H376','#1a0c04',3))+''.join(lit(f'M{x} 144H{x+18}L{x+17} 246H{x+1}Z',lin([(0,'#d8982e',1),(1,'#5e3a0c',1)]),'#fff0b0',None,1.8) for x in(160,342))+lit('M240 140H280V176Q260 190 240 176Z',lin([(0,'#ffd97a',1),(1,'#8a5a14',1)]),'#fff',None,2,.8,oval(260,156,5) and P('M256 152a4 4 0 1 1 8 0l2 14h-12z',K))
    for x,y in((92,244),(116,250),(404,248),(436,242),(424,254),(70,252)): o+=f'<ellipse cx="{x}" cy="{y+3}" rx="13" ry="5.5" fill="#7a4a0c"/><ellipse cx="{x}" cy="{y}" rx="13" ry="5.5" fill="#ffcf55" stroke="#8a560f" stroke-width="1.2"/>'
    return o+sparks(70,90,-30,340,190,'#ffe9a0',3)
def c_novidade(w,h):
    """portal de energia: atualização, lançamento, item novo"""
    o=bg(w,h,[(0,'#0a0620',1),(1,'#05030f',1)])+glow(260,120,360,'#7a4cff',.9)+tex(w+60,h,'#3a1c8a',.5,15,'.008 .02')
    for q,(a,b,c,wd) in enumerate(((128,120,'#5a2fe0',16),(112,106,'#a27bff',7),(98,92,'#e4d6ff',3))): o+=f'<ellipse cx="260" cy="126" rx="{a}" ry="{b}" fill="none" stroke="{c}" stroke-width="{wd}" {"filter=\"url(#b5)\"" if q==0 else ""}/>'
    o+=f'<ellipse cx="260" cy="126" rx="94" ry="88" fill="{rad([(0,"#ffffff",1),(.35,"#c9b2ff",.95),(1,"#4a1fc0",.85)])}"/>'+''.join(S('M'+'L'.join(f'{260+(10+t*3.6)*math.cos(t*.42+k*2.09):.0f} {126+(9+t*3.3)*math.sin(t*.42+k*2.09):.0f}' for t in range(22)),'#fff',2.4,.5) for k in range(3))
    for k in range(12):
        a=k*math.pi/6;x,y=260+146*math.cos(a),126+136*math.sin(a);o+=f'<g transform="translate({x:.0f} {y:.0f}) rotate({math.degrees(a)+90:.0f}) scale(.8)">'+S(('M-6 8V-8L6 8V-8','M0 9V-9L7 -2M0 0L-7 6','M-6 -8H6L-6 8H6','M0 9V-9M-6 -4L0 -9L6 -4')[k%4],'#e4d6ff',2.6,.9)+'</g>'
    o+=ground(246,'#070412','#a27bff')
    p=dict(h=(260,150),s1=(245,170),s2=(275,170),q1=(250,212),q2=(270,212),e1=(222,164),m1=(204,144),e2=(298,164),m2=(316,144),j1=(246,234),p1=(242,256),j2=(274,234),p2=(278,256),v1=-1,v2=1)
    return o+sil(man(p,.9,'M246 166Q260 158 274 166C284 200 292 232 300 256Q260 246 220 256C228 232 236 200 246 166Z'),'#e4d6ff','#e4d6ff','#05030c',2.2)+sparks(80,60,-30,400,280,'#d9c4ff',9)
def c_bug(w,h):
    """tela quebrada, código e caveira de pixel"""
    o=bg(w,h,[(0,'#030a06',1),(1,'#010402',1)])+glow(260,120,330,'#1fdc6a',.55);rd=random.Random(7)
    o+=''.join(T(x,y,rd.choice('01{}<>/;=#'),17,'Medium','#1fae5a','start',f'opacity="{rd.uniform(.08,.45):.2f}"') for x in range(-40,560,26) for y in range(-20,250,21))
    o+=lit('M96 6H424Q438 6 438 20V208Q438 222 424 222H96Q82 222 82 208V20Q82 6 96 6Z','#0b120e','#6dffa8','#1fdc6a',3)+R(98,22,324,184,lin([(0,'#062b16',1),(1,'#03140b',1)]))
    sk=['..XXXXXXX..','.XXXXXXXXX.','XXXXXXXXXXX','XX..XXX..XX','XX..XXX..XX','XXXXX.XXXXX','.XXXX.XXXX.','..XXXXXXX..','..X.X.X.X..','..X.X.X.X..']
    for dx,c,op in((-6,'#ff2f4a',.75),(6,'#2fd0ff',.75),(0,'#d8ffe6',1)): o+=f'<g opacity="{op}">'+''.join(R(188+i*13+dx,44+j*13,13.4,13.4,c) for j,row in enumerate(sk) for i,v in enumerate(row) if v=='X')+'</g>'
    for y,q,dx in((66,7,22),(104,10,-26),(140,6,18)): o+=R(98,y,324,q,'#04190e')+R(188+dx,y,143,q,'#d8ffe6','opacity=".8"')
    o+=S('M422 40L356 74L372 102L318 120L336 166M356 74L312 60M372 102L420 122M318 120L268 130','#eafff2',1.8,.9)+''.join(S(f'M98 {y}H422','#000',1.4,.35) for y in range(24,206,5))
    o+=P('M230 222H290L300 250H220Z','#0b120e')+P('M-60 248H600V500H-60Z','#020604')+S('M-60 248H600','#1fdc6a',1.8,.6)
    return o+glow(424,210,70,'#ffe08a',.9)+sparks(34,380,150,110,110,'#ffe9a0',4)
def c_boss(w,h):
    """dragão cuspindo fogo num guerreiro sozinho"""
    o=bg(w,h,[(0,'#14040a',1),(.55,'#7a1712',1),(.85,'#e8641f',1),(1,'#14060a',1)])+glow(200,190,320,'#ff9a2e',.85)+tex(w+60,h,'#2a060c',.55,8,'.006 .03')
    dr=['M600 260C560 190 520 178 470 176C430 172 404 150 392 118C384 96 366 88 346 92L322 104L276 112L268 122L300 128L280 138L286 146L330 146C346 152 352 170 356 192C364 232 392 256 430 262Z','M352 92L372 58L380 92ZM376 92L404 62L402 104Z','M396 116L418 100L412 130ZM410 142L436 128L428 156ZM434 162L464 148L454 174Z']
    wing=['M440 178C424 110 440 40 500 -40C520 -10 560 -30 620 -60V210C590 160 560 170 548 196C536 164 508 160 494 184C480 164 458 162 440 178Z']
    o+=sil(wing,'#ff9a4a',None,'#1c060a',3)+S('M446 172C450 110 470 40 500 -36M494 182C506 110 530 40 560 -20M548 194C566 130 590 60 610 10','#5a1712',3,.9)+sil(dr,'#ffb35a',None,'#0b0306',3)+S('M400 140C410 168 440 186 480 188M372 118C380 150 392 176 420 196','#4a1210',3,.8)
    o+=f'<g filter="url(#b2)">{P("M334 106L354 102L346 112Z","#ffe066")}</g>'
    for d,c,b in(('M284 130C230 120 190 150 150 160C110 172 80 190 60 226C110 214 150 226 190 208C230 192 262 160 284 140Z','#ff4a12',5),('M282 132C236 130 200 158 164 168C130 180 110 194 96 214C140 204 170 208 202 192C236 176 264 152 282 138Z','#ff9a24',2),('M280 133C244 136 214 160 184 172C160 182 144 192 134 202C166 196 190 194 212 182C240 166 264 148 280 137Z','#fff0b0',2)): o+=f'<g filter="url(#b{b})">{P(d,c)}</g>'
    o+=ground(250,'#0a0306','#ff8a3a')
    p=dict(h=(74,146),s1=(58,164),s2=(88,164),q1=(60,206),q2=(78,206),e1=(50,186),m1=(70,196),e2=(108,172),m2=(116,186),j1=(46,228),p1=(32,250),j2=(96,226),p2=(98,250),v1=1,v2=1)
    o+=sil(man(p,.94,'M66 160C44 170 22 196 -4 196C10 206 6 218 -6 228C20 228 42 232 56 238Z'),None,'#ffd58a','#080306',3)+shield(122,186,.7,6,'#1a0d10','#ffd58a')
    return o+sparks(110,-20,-20,420,270,'#ffc24a',3)
def c_festa(w,h):
    """trono e coroa: vitória, recorde, comemoração"""
    o=bg(w,h,[(0,'#1a0808',1),(1,'#080304',1)])+glow(260,90,360,'#ffb52e',.85)+''.join(P(f'M{260+q*26-10} -60L{260+q*88-26} 420H{260+q*88+26}L{260+q*26+10} -60Z','#ffd36a','opacity=".08"') for q in range(-4,5))
    for x,m in((44,1),(476,-1)): o+=f'<g transform="translate({x} 0) scale({m} 1)">'+lit('M-26 -60H26V176L0 154L-26 176Z',lin([(0,'#a3141d',1),(1,'#4a080d',1)]),GOLD,None,3,.9,P('M0 40L8 62H30L12 75L19 97L0 84L-19 97L-12 75L-30 62H-8Z',GOLD,'transform="scale(.7) translate(0 40)"'))+'</g>'
    o+=ground(248,'#0a0405','#ffb23e')+P('M150 262L166 232H354L370 262Z','#1c0c0a')+S('M166 232H354',GOLD,2,.8)
    o+=lit('M196 236V70L182 28L212 48L234 8L260 34L286 8L308 48L338 28L324 70V236Z',lin([(0,'#4a2a14',1),(1,'#170b06',1)]),GOLD,GOLD,3,.95,P('M212 74H308V170H212Z','#7a0f17')+''.join(f'<circle cx="{x}" cy="{y}" r="2.6" fill="{GOLD}"/>' for x in(228,260,292) for y in(92,122,152)))+lit('M180 158H214V236H180ZM306 158H340V236H306Z',lin([(0,'#5a3418',1),(1,'#1c0d06',1)]),GOLD,GOLD,2.6)+lit('M206 176H314V206H206Z','#8f121b',GOLD,None,2.6)
    o+=lit('M214 176L206 128L232 150L260 112L288 150L314 128L306 176Q260 188 214 176Z',lin([(0,'#fff0b0',1),(.5,'#f2b32e',1),(1,'#8a560f',1)]),'#fff','#7a4a0c',2.4,.9,S('M216 168Q260 180 304 168','#7a4a0c',2.6))+''.join(f'<circle cx="{x}" cy="{y}" r="5.4" fill="{c}" stroke="#7a4a0c" stroke-width="1.4"/>' for x,y,c in((206,126,'#ff4a4a'),(260,110,'#5fc8ff'),(314,126,'#ff4a4a')))
    return o+glow(260,140,120,'#fff2c0',.28)+sparks(90,60,-40,400,290,'#ffe08a',11,4)
def c_briga(w,h):
    """dois perfis gritando um na cara do outro"""
    o=R(-60,-60,320,h+120,lin([(0,'#5c0a12',1),(1,'#1a0306',1)]))+R(260,-60,360,h+120,lin([(0,'#0c2a5e',1),(1,'#040b1c',1)]))+glow(260,128,240,'#fff0d0',.95)
    face='M-60 330V250C-20 236 24 232 44 214C54 204 50 196 40 188C2 176 -8 120 14 78C40 32 104 20 140 48C158 62 162 80 162 94L160 104L184 128Q186 134 172 136L170 144L186 148L162 156L160 176L178 184L168 192C168 206 158 216 136 212L116 208C108 220 112 236 132 246C160 258 178 290 180 330Z'
    o+=sil([face],None,'#ffd9a0','#0a0306',4)+f'<g transform="translate(520 0) scale(-1 1)">'+sil([face],None,'#cfe6ff','#03060e',4)+'</g>'
    o+=S('M118 86L150 96M112 80L146 88','#ff9a5a',3,.8)+S('M402 86L370 96M408 80L374 88','#8fc0ff',3,.8)
    for m,c in((1,'#ffd9a0'),(-1,'#cfe6ff')): o+=f'<g transform="translate(260 164) scale({-m} 1)">'+''.join(S(f'M58 {a}L22 {b}',c,q,.9) for a,b,q in((-22,-34,3),(-8,-12,4),(8,10,4),(20,32,3)))+'</g>'
    return o+P('M268 -60L240 70L272 116L246 170L282 240L258 330L276 420L300 230L266 172L292 114L262 68L290 -60Z','#fff6df')+sparks(50,190,20,140,230,'#fff0c0',5)
def c_bebida(w,h):
    o=bg(w,h,[(0,'#241008',1),(1,'#0a0405',1)])+glow(240,90,340,'#ff9a2e',.7)
    for x,q,c in((400,128,'#28442b'),(440,104,'#4a1a16'),(476,140,'#2c2440'),(36,110,'#4a1a16'),(70,142,'#28442b'),(-6,126,'#2c2440')): o+=lit(f'M{x} 236V{236-q*.62:.0f}Q{x} {236-q*.72:.0f} {x+9} {236-q*.76:.0f}V{236-q}H{x+19}V{236-q*.76:.0f}Q{x+28} {236-q*.72:.0f} {x+28} {236-q*.62:.0f}V236Z',c,GOLD,None,2.2,.7)
    o+=P('M-60 236H600V500H-60Z','#1a0c07')+S('M-60 236H600','#ff9a3e',2.4,.8)+'<g transform="translate(62 14) scale(1.06)">'
    o+=lit('M238 92C296 84 300 170 236 166L237 148C270 150 270 106 237 110Z','#6b4a24','#ffd58a','#fff',2.6)+lit('M132 66H242L234 214Q188 224 140 214Z',lin([(0,'#ffdf7a',1),(.5,'#f0992a',1),(1,'#8a430e',1)]),'#fff2c0','#5a2608',4,.9,''.join(S(f'M{x} 84L{x+3} 208','#7a3a0c',4,.5) for x in(158,186,214))+''.join(f'<circle cx="{a}" cy="{b}" r="{c}" fill="#fff1b8" opacity=".8"/>' for a,b,c in((150,180,3),(172,150,2.4),(200,190,3),(224,140,2.5),(196,120,2),(168,110,2.6))))
    return o+lit('M120 74C112 46 142 34 158 44C170 24 200 26 208 42C230 30 260 48 250 72C256 92 238 98 230 88C226 112 212 116 208 92C180 100 150 98 142 88C132 100 120 92 120 74Z','#fff6e2','#fff','#d8a35a',3,.9)+'</g>'
def c_madrugada(w,h):
    """quarto escuro, um cara no computador e a cidade dormindo"""
    o=bg(w,h,[(0,'#070a1c',1),(1,'#03040b',1)])+R(38,-10,200,170,'#0f1d47')+f'<circle cx="190" cy="42" r="24" fill="#f4f1dc"/>'+glow(190,42,90,'#dfe8ff',.6);rd=random.Random(6);x=38
    while x<238:
        q=rd.randint(18,34);t=rd.randint(40,100);q=min(q,238-x);o+=R(x,160-t,q,t,'#060b1f')+''.join(R(x+5+a*8,166-t+b*12,3.4,5,'#ffd97a') for a in range(max(0,(q-8)//8)) for b in range(t//14) if rd.random()<.3);x+=q
    o+=S('M38 -10V160H238V-10M138 -10V160M38 76H238','#1b2036',5)+glow(384,130,250,'#4aa0ff',.8)+R(318,70,144,92,'#02040a')+R(325,77,130,78,lin([(0,'#bfe4ff',1),(1,'#3a86e0',1)]))+R(384,162,14,20,'#02040a')
    o+=P('M-60 182H600V500H-60Z','#04060e')+S('M250 182H600','#7fc0ff',2,.8)
    o+=sil([oval(262,96,25,29),limb(262,114,258,136,12,16),'M196 290C196 190 212 146 256 140C300 142 316 176 320 230L322 290Z',limb(296,164,332,190,17,11),limb(332,190,366,180,10,7),'M170 290V170Q172 134 196 130L204 290Z'],None,'#8fd0ff','#02040a',3.4)+S('M240 84Q262 60 286 88',"#02040a",9)+S('M239 86Q262 60 287 90','#7fc0ff',1.6,.8)
    return o+''.join(lit(f'M{x} {y}h22v-26h-22z','#0d1428','#7fc0ff',None,1.6,.6) for x,y in((480,182),(506,182),(492,156)))
def c_romance(w,h):
    """coração de pedra rachado"""
    o=bg(w,h,[(0,'#22061a',1),(1,'#0a0208',1)])+glow(260,120,340,'#ff2f6a',.7)
    hh='M260 236C150 170 128 110 146 64C166 18 232 16 260 66C288 16 354 18 374 64C392 110 370 170 260 236Z'
    o+=lit(hh,lin([(0,'#ff5a7f',1),(.5,'#b3123c',1),(1,'#3d0416',1)]),'#ffd0dc','#ff8aa6',4,.9,'<g filter="url(#b5)">'+P('M166 72Q180 40 214 44Q180 60 176 104Z','#fff','opacity=".7"')+'</g>')
    o+=P('M262 60L236 104L274 132L244 170L266 200L256 240L280 196L258 170L290 130L252 102L272 66Z','#0a0208')+S('M262 60L236 104L274 132L244 170L266 200','#ffd0dc',2,.8)
    return o+ground(250,'#080206','#ff5a86')+sparks(70,90,-10,340,270,'#ff9ab8',5)
def c_geral(w,h):
    """fogueira: a turma em volta, contando história"""
    o=bg(w,h,[(0,'#060a1a',1),(.7,'#152036',1),(1,'#0a0c14',1)]);rd=random.Random(1)
    o+=''.join(f'<circle cx="{rd.randint(-50,570)}" cy="{rd.randint(-50,150)}" r="{rd.uniform(.6,1.9):.1f}" fill="#dfe8ff" opacity="{rd.uniform(.3,1):.2f}"/>' for _ in range(90))+f'<g opacity=".7">{castle(412,214,.62,"#0c1426")}</g>'
    o+=P('M-60 214L-10 150L30 196L70 130L116 200L160 160L200 214Z','#0a1020')+glow(260,200,300,'#ff8a2a',.9)+ground(238,'#0a0608','#ff9a3e')
    for d,c in(('M222 244C196 196 236 176 232 120C264 144 256 172 274 154C286 134 280 112 296 96C300 140 330 160 312 210C308 230 300 240 292 246Z','#ff5a1f'),('M238 244C224 210 250 194 248 160C268 182 266 196 278 184C290 206 296 226 282 246Z','#ffb23e'),('M250 244C244 222 258 214 258 198C272 212 274 228 268 246Z','#fff2c0')): o+=f'<g filter="url(#b2)">{P(d,c)}</g>'
    o+=S('M212 250L308 236M216 236L306 252','#1c0e08',9)
    seat=lambda m,x,k,l:f'<g transform="translate({x} {236-0}) scale({m*k} {k})">'+sil([oval(-6,-92,11,13),limb(-6,-80,-12,-70,7,11),'M-30 -72Q-10 -84 6 -70C14 -48 12 -22 14 0H-44C-46 -30 -44 -56 -30 -72Z',limb(6,-60,26,-36,8,6),limb(26,-36,48,-40,6,5),limb(-4,-8,34,-26,11,8),limb(34,-26,38,6,8,6)],None,l,'#050308',2.6)+'</g>'
    return o+seat(1,150,1.08,'#ffc06a')+seat(-1,372,1.08,'#ffc06a')+seat(1,64,.92,'#ff9a4a')+seat(-1,460,.92,'#ff9a4a')+sparks(80,170,-20,180,230,'#ffc860',2)

def c_guerra(w,h):
    """a cena da capa, fechada nos dois cavaleiros, para quando a guerra não é a principal"""
    return f'<g transform="translate(-52 -158) scale(.56)">{hero(True)}</g>'

CENAS={'guerra':(c_guerra,'guerra ou batalha entre guilds ou dois lados'),'servidor':(c_servidor,'servidor ou sistema caiu, travou, pegou fogo; o DEV se deu mal'),'bug':(c_bug,'bug, erro, hack, vírus, item quebrado'),'novidade':(c_novidade,'atualização, lançamento, evento ou item novo'),'x1':(c_x1,'x1, duelo, desafio entre duas pessoas'),
 'briga':(c_briga,'discussão, xingamento, bate-boca'),'boss':(c_boss,'boss, monstro, desafio enorme, alguém contra todos'),'deserto':(c_deserto,'upar, farmar, matar up, mapa, treino'),'removido':(c_removido,'expulso, banido, removido, kikado'),'saida':(c_saida,'saiu da guild ou do grupo, desistiu, foi embora triste'),
 'dinheiro':(c_dinheiro,'dinheiro, venda, compra, aposta, item caro'),'festa':(c_festa,'vitória, comemoração, recorde, alguém se achando'),'bebida':(c_bebida,'bebida, festa, bar, bêbado'),'praia':(c_praia,'praia, viagem, férias, foto'),'madrugada':(c_madrugada,'madrugada, vício, sem dormir, trabalho no computador'),
 'romance':(c_romance,'namoro, casamento, briga de casal, fora, transa'),'geral':(c_geral,'qualquer outro assunto')}


def tex_box(x,y,w,h): return f'<g transform="translate({x} {y})">{tex(w,h,"#2a0508",.5,21,".005 .04")}</g>'

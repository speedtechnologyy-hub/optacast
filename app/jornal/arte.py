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
def hero():
    # desenhado mais largo que a página (de -240 a 1320), porque a página reduz e corta
    o=R(-240,-120,1560,1230,lin([(0,'#12070b',1),(.35,'#5a0d14',1),(.62,'#c4331c',1),(.8,'#ff9a3c',1),(1,'#1a070a',1)]))
    o+=glow(560,520,620,'#ff7a2a',.8)+f'<circle cx="560" cy="500" r="292" fill="{lin([(0,"#fff0c2",1),(.45,"#ffb347",1),(1,"#e8401f",1)])}"/>'+f'<g transform="translate(-240 -120)">{tex(1560,1230,"#2a060c",.5,7,".006 .035")}</g>'
    o+=f'<g opacity=".62">{castle(170,770,1.05,"#6b1218")}{castle(930,760,.95,"#6b1218")}{castle(-130,790,.8,"#6b1218")}{castle(1230,790,.85,"#6b1218")}</g>'+smoke(22,-240,680,1560,110,'#ff9d55',3,op=.5)
    o+=''.join(S(f'M{x} {y}q{8*k} {-10*k} {16*k} 0q{8*k} {-10*k} {16*k} 0',K,3*k) for x,y,k in((250,330,1),(300,300,.8),(216,372,.7),(836,410,1),(884,384,.7),(790,372,.6)))
    # linha de exército ao fundo
    rd=random.Random(8);a=''
    for x in range(-248,1330,17):
        y=806+20*math.sin(x/90)+rd.uniform(-5,5)-34*min(540,abs(x-540))/540
        a+=P(f'M{x-9} {y+70:.0f}V{y+16:.0f}Q{x} {y+2:.0f} {x+9} {y+16:.0f}V{y+70:.0f}Z','#3a0a10')+f'<circle cx="{x}" cy="{y:.0f}" r="6.5" fill="#3a0a10"/>'+(S(f'M{x+8} {y+20:.0f}l{rd.uniform(-5,7):.0f} {-rd.uniform(56,96):.0f}','#3a0a10',2.6) if rd.random()<.55 else '')
    o+=a+P('M-250 832H1330V1000H-250Z','#3a0a10')+''.join(flag(x,y,q,'#7c0f17',s) for x,y,q,s in((120,800,150,.7),(296,812,120,-.6),(780,812,128,.62),(980,790,160,-.75)))+smoke(18,-240,820,1560,60,'#b5331c',11,op=.55)
    # monte
    o+=P('M-250 1110V934H-20Q120 902 230 884T430 826Q540 796 650 824T860 890T1100 934H1330V1110Z','#0f0a10')+S('M-250 934H-20Q120 902 230 884T430 826Q540 796 650 824T860 890T1100 934H1330','#ff8a3a',3,.75)
    o+=sword('translate(300 800) rotate(168)',120)+sword('translate(196 850) rotate(196)',110)+sword('translate(742 792) rotate(190)',112)+flag(836,900,150,'#24408c',.8,'#7fa2ff',14)
    o+=body(420,856,1,-10)+body(640,858,1.05,14)+body(250,908,1.1,8)+shield(352,878,.8,-28,'#1c2f6e','#6f97ff')+shield(716,880,.75,34,'#1c2f6e','#6f97ff')
    o+=f'<g transform="translate(546 836) scale(1.12)">{knight()}</g>'
    o+=smoke(10,300,820,520,60,'#ff8c42',21,(30,80),.42,12)
    o+=f'<g transform="translate(872 902) scale(1.12)">{kneel()}</g>'
    o+=smoke(16,-240,940,1560,60,'#2a0a10',5,op=.8)+sparks(170,-240,120,1560,860,'#ffd27a',4)+sparks(48,-240,300,1560,680,'#ff5a2a',14,3.4)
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
def ground(y,c,edge,a=0): return P(f'M-60 {y}Q120 {y-22+a} 270 {y-4}T600 {y-12}V500H-60Z',c)+S(f'M-60 {y}Q120 {y-22+a} 270 {y-4}T600 {y-12}',edge,2.4,.75)


def tex_box(x,y,w,h): return f'<g transform="translate({x} {y})">{tex(w,h,"#2a0508",.5,21,".005 .04")}</g>'

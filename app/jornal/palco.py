"""Monta a cena de cada notícia: lugar + personagens com pose e expressão + objeto + balão com a fala real + carimbo.
Tudo em vetor. Base de 520 x 300; o chão fica perto de y=246 e a legenda cobre o que passa disso."""
from __future__ import annotations

import math
import random

from . import arte as a
from .arte import GOLD, K, RED, P, R, S, T, body, castle, flag, glow, ground, limb, lin, lit, oval, rad, shield, smoke, sparks, sword, tex

# ------------------------------------------------------------ lugares: (desenho, luz da esquerda, luz da direita)
def _ceu(s): return R(-60, -60, 640, 620, lin(s))
def _tijolo(cores, seed=2):
    rd = random.Random(seed)
    return ''.join(R(c * 78 + (39 if r % 2 else 0), -60 + r * 34, 75, 31, rd.choice(cores)) for r in range(12) for c in range(-2, 9))
def l_praia():
    o = _ceu([(0, '#1b1446', 1), (.3, '#8a2a6e', 1), (.42, '#ff7a4a', 1), (.455, '#ffd28a', 1), (.46, '#7a2b5c', 1), (1, '#170a22', 1)])
    o += glow(262, 212, 270, '#ffcf7a', .95) + P('M170 222A92 92 0 0 1 354 222Z', lin([(0, '#fff6d0', 1), (1, '#ff9a4a', 1)]));rd = random.Random(5)
    for k in range(6): w = rd.uniform(60, 170);o += S(f'M{262 - w / 2:.0f} {228 + k * 5}h{w:.0f}', '#ffd79a', 2.2, .7)
    o += a.sil(['M476 262C484 190 474 126 450 66L460 62C492 124 504 194 498 262Z', 'M456 64C416 26 366 30 332 62C372 50 416 54 456 66Z', 'M456 64C432 16 386 -6 342 2C386 14 426 36 456 66Z', 'M456 64C466 16 506 -8 556 0C514 16 480 36 456 66Z', 'M456 64C502 40 544 56 570 96C532 74 496 68 456 68Z', 'M456 64C436 84 416 106 412 142C434 114 450 92 460 66Z'], '#ffb27a', None, '#0b050f', 2)
    return o + P('M-60 244Q160 226 330 240T640 232V560H-60Z', '#0e0611') + S('M-60 244Q160 226 330 240T640 232', '#ff9d6a', 2.2, .8), '#ffd08a', '#ffb27a'
def l_deserto():
    o = _ceu([(0, '#3a1a4a', 1), (.28, '#c2502f', 1), (.5, '#ffb24a', 1), (1, '#6b2c14', 1)]) + glow(110, 120, 230, '#fff0b8', .9) + '<circle cx="110" cy="126" r="42" fill="#fff3cd"/>' + tex(600, 320, '#5a1c2a', .4, 9, '.006 .03')
    o += P('M-60 214L20 176L96 206L190 162L280 210L360 184L460 214L600 178V320H-60Z', '#8a3a20', 'opacity=".8"')
    return o + P('M-60 240Q100 218 260 238T640 230V560H-60Z', '#321210') + S('M-60 240Q100 218 260 238T640 230', '#ffa64d', 2.4, .9), '#ffcf7a', '#ff9a4a'
def l_castelo():
    o = _ceu([(0, '#14101c', 1), (1, '#0a070d', 1)]) + _tijolo(['#1b1722', '#211c2a', '#17131d'])
    for x, m in((52, 1), (468, -1)): o += f'<g transform="translate({x} -14) scale({m} 1)">' + lit('M-28 -60H28V160L0 138L-28 160Z', lin([(0, '#a3141d', 1), (1, '#4a080d', 1)]), GOLD, None, 3, .9, P('M0 20L8 42H30L12 55L19 77L0 64L-19 77L-12 55L-30 42H-8Z', GOLD, 'transform="scale(.7) translate(0 50)"')) + '</g>'
    for x in(150, 370): o += R(x - 3, 74, 6, 40, '#1c1510') + f'<g filter="url(#b2)">{P(f"M{x - 10} 76Q{x - 15} 52 {x} 28Q{x + 15} 54 {x + 10} 76Z", "#ff8a2a")}{P(f"M{x - 5} 75Q{x - 6} 60 {x} 48Q{x + 7} 62 {x + 5} 75Z", "#ffe08a")}</g>' + glow(x, 62, 130, '#ff8a2a', .6)
    return o + glow(260, 150, 260, '#ff9a3e', .35) + ground(244, '#0a0709', '#ff9a3e'), '#ffb45a', '#ffb45a'
def l_batalha():
    o = _ceu([(0, '#2a080c', 1), (.3, '#a02318', 1), (.48, '#ff9a3c', 1), (1, '#1a070a', 1)]) + glow(260, 140, 330, '#ff8a2a', .8) + f'<circle cx="260" cy="128" r="108" fill="{lin([(0, "#fff0c2", 1), (1, "#ff8a30", 1)])}"/>' + tex(600, 320, '#2a060c', .5, 7, '.006 .035')
    o += f'<g opacity=".6">{castle(64, 226, .5, "#6b1218")}{castle(466, 226, .46, "#6b1218")}</g>';rd = random.Random(8)
    for x in range(-50, 580, 12): y = 222 + rd.uniform(-3, 3);o += f'<circle cx="{x}" cy="{y:.0f}" r="4.4" fill="#3a0a10"/>' + R(x - 6, y + 3, 12, 40, '#3a0a10') + (S(f'M{x + 5} {y + 12:.0f}l{rd.uniform(-3, 4):.0f} {-rd.uniform(34, 58):.0f}', '#3a0a10', 1.8) if rd.random() < .5 else '')
    return o + smoke(8, -40, 222, 620, 30, '#b5331c', 11, (40, 90), .5, 12) + ground(246, '#0f0a10', '#ff8a3a') + sparks(70, 0, -20, 520, 260, '#ffd27a', 4), GOLD, '#ff7a4a'
def l_servidor():
    c = '#39e0c8';o = _ceu([(0, '#04191c', 1), (1, '#020a0d', 1)]) + glow(200, 110, 320, '#1fb8a6', .6)
    for x in(-26, 66, 158): o += R(x, -30, 82, 280, '#070d10') + S(f'M{x} -30V250M{x + 82} -30V250', '#123036', 2) + ''.join(R(x + 7, -20 + k * 22, 68, 16, '#0f1a1e') + f'<circle cx="{x + 15}" cy="{-12 + k * 22}" r="2.2" fill="{random.Random(x * 31 + k).choice([c, c, "#ff4a4a", GOLD])}"/>' + S(f'M{x + 26} {-12 + k * 22}h40', '#1c3238', 2.2) for k in range(12))
    o += R(300, 16, 190, 116, '#020507') + R(306, 22, 178, 104, lin([(0, '#0c4a48', 1), (1, '#0a2f33', 1)])) + ''.join(S(f'M318 {38 + k * 12}h{random.Random(k).randint(40, 150)}', c, 2.4, .6) for k in range(7))
    return o + ground(244, '#04070a', c), c, '#ff9a4a'
def l_quarto():
    o = _ceu([(0, '#070a1c', 1), (1, '#03040b', 1)]) + R(176, -10, 168, 150, '#0f1d47') + '<circle cx="304" cy="30" r="20" fill="#f4f1dc"/>' + glow(304, 30, 80, '#dfe8ff', .6);rd = random.Random(6);x = 176
    while x < 344:
        q = min(rd.randint(18, 34), 344 - x);t = rd.randint(36, 88);o += R(x, 140 - t, q, t, '#060b1f') + ''.join(R(x + 5 + i * 8, 146 - t + b * 12, 3.4, 5, '#ffd97a') for i in range(max(0, (q - 8) // 8)) for b in range(t // 14) if rd.random() < .35);x += q
    return o + S('M176 -10V140H344V-10M260 -10V140M176 66H344', '#1b2036', 5) + glow(260, 110, 300, '#4aa0ff', .3) + ground(246, '#04060e', '#5fa8ff'), '#8fd0ff', '#8fd0ff'
def l_bar():
    o = _ceu([(0, '#241008', 1), (1, '#0a0405', 1)]) + glow(260, 60, 340, '#ff9a2e', .75);rd = random.Random(3)
    for y in(60, 132):
        o += S(f'M-60 {y}H580', '#5a2f14', 6)
        for x in range(-40, 560, 30):
            q = rd.randint(34, 54);c = rd.choice(['#28442b', '#4a1a16', '#2c2440', '#5a3a12']);o += lit(f'M{x} {y - 3}V{y - q * .62:.0f}Q{x} {y - q * .74:.0f} {x + 5} {y - q * .78:.0f}V{y - q}H{x + 11}V{y - q * .78:.0f}Q{x + 16} {y - q * .74:.0f} {x + 16} {y - q * .62:.0f}V{y - 3}Z', c, GOLD, None, 1.4, .6)
    for x in(130, 390): o += S(f'M{x} -60V-6', '#120805', 3) + P(f'M{x - 26} 14Q{x} -26 {x + 26} 14Z', '#2a1408') + glow(x, 20, 90, '#ffd27a', .9)
    return o + ground(246, '#1a0c07', '#ff9a3e'), '#ffc06a', '#ffc06a'
def l_rua():
    o = _ceu([(0, '#0a0f24', 1), (.45, '#2a3560', 1), (1, '#05070f', 1)]) + '<circle cx="410" cy="40" r="26" fill="#e8ecff"/>' + glow(410, 40, 120, '#c8d4ff', .6);rd = random.Random(12);x = -60
    while x < 580:
        q = rd.randint(46, 80);t = rd.randint(90, 200);o += R(x, 244 - t, q, t, rd.choice(['#0b1128', '#0e1530', '#090e20'])) + ''.join(R(x + 8 + i * 13, 254 - t + b * 17, 6, 9, rd.choice(['#ffd97a', '#ffc25a'])) for i in range((q - 10) // 13) for b in range((t - 24) // 17) if rd.random() < .38);x += q + 2
    return o + S('M70 250V70Q70 54 92 54', '#05070f', 6) + glow(96, 62, 120, '#ffd27a', .85) + ground(246, '#05070f', '#8fa8e8'), '#ffd9a0', '#a9c0ff'
def l_portal():
    o = _ceu([(0, '#0a0620', 1), (1, '#05030f', 1)]) + glow(260, 110, 360, '#7a4cff', .9) + tex(600, 320, '#3a1c8a', .5, 15, '.008 .02')
    for i, (p, q, c, w) in enumerate(((132, 124, '#5a2fe0', 16), (116, 110, '#a27bff', 7), (102, 96, '#e4d6ff', 3))): o += f'<ellipse cx="260" cy="110" rx="{p}" ry="{q}" fill="none" stroke="{c}" stroke-width="{w}" {"filter=\"url(#b5)\"" if i == 0 else ""}/>'
    o += f'<ellipse cx="260" cy="110" rx="98" ry="92" fill="{rad([(0, "#ffffff", 1), (.35, "#c9b2ff", .95), (1, "#4a1fc0", .85)])}"/>' + ''.join(S('M' + 'L'.join(f'{260 + (10 + t * 3.8) * math.cos(t * .42 + k * 2.09):.0f} {110 + (9 + t * 3.5) * math.sin(t * .42 + k * 2.09):.0f}' for t in range(22)), '#fff', 2.4, .5) for k in range(3))
    return o + ground(246, '#070412', '#a27bff') + sparks(70, 60, -30, 400, 270, '#d9c4ff', 9), '#d9c4ff', '#d9c4ff'
def l_noite():
    o = _ceu([(0, '#050b1e', 1), (.34, '#163a63', 1), (.52, '#5e93b0', 1), (1, '#0a1420', 1)]) + glow(260, 104, 330, '#bfe4ff', .7) + f'<circle cx="260" cy="104" r="96" fill="{lin([(0, "#ffffff", 1), (1, "#a9d3ea", 1)])}"/>' + tex(600, 320, '#0a1c38', .5, 12, '.005 .03')
    return o + smoke(8, -40, 220, 620, 40, '#7fb0cc', 3, op=.5) + ground(244, '#060a12', '#8fd0f0'), '#dff3ff', '#dff3ff'
LUGARES = {'praia': (l_praia, 'praia, viagem, férias'), 'deserto': (l_deserto, 'deserto, mapa de upar, farm'), 'castelo': (l_castelo, 'castelo, sede da guild, reunião, call'), 'batalha': (l_batalha, 'campo de guerra entre guilds'),
           'servidor': (l_servidor, 'sala dos servidores, DEV, sistema'), 'quarto': (l_quarto, 'casa, quarto, madrugada, família'), 'bar': (l_bar, 'bar, bebida, festa'), 'rua': (l_rua, 'cidade, rua, trabalho, comércio'),
           'portal': (l_portal, 'atualização, evento, item novo'), 'noite': (l_noite, 'duelo, x1, clima tenso')}

# ------------------------------------------------------------ gente: juntas de cada pose, virada para a direita, pés em y=0
POSES = {
    'parado': (dict(h=(4, -152), s=(0, -127), q=(-1, -82), e1=(-13, -104), m1=(-8, -80), e2=(12, -104), m2=(18, -82), j1=(-6, -42), p1=(-9, -4), j2=(7, -42), p2=(9, -4)), 0, 'de pé, sério'),
    'gritando': (dict(h=(19, -146), s=(8, -123), q=(-4, -80), e1=(-14, -108), m1=(-24, -86), e2=(32, -124), m2=(60, -130), j1=(-20, -42), p1=(-36, -4), j2=(14, -44), p2=(18, -4)), 1, 'gritando e apontando o dedo, dando bronca'),
    'rindo': (dict(h=(-8, -150), s=(-4, -126), q=(4, -82), e1=(-16, -104), m1=(4, -96), e2=(18, -116), m2=(46, -122), j1=(-4, -42), p1=(-10, -4), j2=(14, -42), p2=(18, -4)), 1, 'rindo e apontando, debochando'),
    'desespero': (dict(h=(2, -150), s=(0, -125), q=(0, -81), e1=(-25, -138), m1=(-8, -164), e2=(27, -142), m2=(11, -168), j1=(-10, -42), p1=(-15, -4), j2=(11, -42), p2=(16, -4)), 1, 'mãos na cabeça, desesperado'),
    'fugindo': (dict(h=(24, -142), s=(12, -121), q=(-4, -82), e1=(-12, -112), m1=(-24, -132), e2=(26, -100), m2=(44, -114), j1=(-28, -62), p1=(-58, -58), j2=(22, -58), p2=(20, -16)), 1, 'correndo, fugindo'),
    'chorando': (dict(h=(15, -139), s=(4, -120), q=(-5, -80), e1=(6, -96), m1=(21, -128), e2=(16, -98), m2=(25, -124), j1=(-8, -42), p1=(-12, -4), j2=(7, -42), p2=(7, -4)), 0, 'chorando, cabeça baixa'),
    'comemorando': (dict(h=(2, -152), s=(0, -127), q=(0, -82), e1=(-22, -150), m1=(-30, -180), e2=(22, -150), m2=(32, -182), j1=(-13, -42), p1=(-22, -4), j2=(13, -42), p2=(22, -4)), 1, 'braços para cima, comemorando'),
    'atacando': (dict(h=(26, -128), s=(12, -108), q=(-10, -70), e1=(-10, -108), m1=(-30, -116), e2=(36, -112), m2=(60, -120), j1=(-40, -38), p1=(-68, -4), j2=(24, -48), p2=(26, -4)), 1, 'atacando com espada'),
    'chutando': (dict(h=(-20, -146), s=(-14, -122), q=(-4, -80), e1=(-36, -116), m1=(-50, -96), e2=(6, -116), m2=(24, -132), j1=(-8, -42), p1=(-12, -4), j2=(28, -86), p2=(66, -96)), 1, 'dando um chute em alguém'),
    'voando': (dict(h=(38, -118), s=(20, -104), q=(-20, -90), e1=(34, -130), m1=(56, -148), e2=(40, -92), m2=(66, -86), j1=(-46, -112), p1=(-78, -118), j2=(-44, -72), p2=(-76, -56)), 1, 'sendo arremessado, expulso, chutado'),
    'caido': (dict(h=(56, -16), s=(34, -14), q=(-10, -12), e1=(52, -6), m1=(76, -4), e2=(20, -26), m2=(6, -10), j1=(-42, -22), p1=(-70, -6), j2=(-44, -8), p2=(-80, -5)), 0, 'caído no chão, derrotado'),
    'selfie': (dict(h=(-2, -152), s=(0, -127), q=(-2, -82), e1=(-20, -108), m1=(-8, -86), e2=(24, -140), m2=(44, -166), j1=(-8, -42), p1=(-12, -4), j2=(10, -42), p2=(16, -4)), 0, 'tirando foto com o celular'),
    'bebendo': (dict(h=(2, -151), s=(0, -126), q=(0, -82), e1=(-15, -104), m1=(-8, -82), e2=(24, -118), m2=(25, -142), j1=(-9, -42), p1=(-14, -4), j2=(10, -42), p2=(14, -4)), 0, 'bebendo'),
    'mandando_a_real': (dict(h=(5, -152), s=(1, -127), q=(-1, -82), e1=(-22, -108), m1=(-7, -86), e2=(24, -120), m2=(29, -152), j1=(-9, -42), p1=(-15, -4), j2=(10, -42), p2=(14, -4)), 1, 'dedo para cima, dando conselho ou explicando'),
}
FACE = 'M-11 6C-16 -8 -9 -19 3 -19C11 -19 14 -13 14 -7L12.5 -4L17.5 3Q18 5.5 14.5 5.5L14.5 8.5L16 10.5L13.5 12L13.5 15.5Q11 19 4 17L0 16V24H-10Z'
GRITO = 'M-11 6C-16 -8 -9 -19 3 -19C11 -19 14 -13 14 -7L12.5 -4L17.5 2Q18 4.5 14.5 4.5L15 7L7 9.5L6 12L13.5 18.5Q12 23 4 20L0 18V25H-10Z'
CORES = [('#34507c', '#1c2438'), ('#7a3340', '#241a26'), ('#3f6a4a', '#1d2620'), ('#7a5a2c', '#261f1a'), ('#5a4486', '#1f1a2e')]


def gente(quem: str, pose: str, x: float, y: float, k: float = 1.2, vira: bool = False, luz=(GOLD, GOLD), cor: int = 0, roupa: str = '') -> str:
    p, boca, _ = POSES[pose]
    war, blue = quem.startswith('guerreiro'), quem == 'guerreiro_azul'
    cl, pant = (('#2c4fae', '#1a2440') if blue else ('#a01a22', '#231a22')) if war else ('#23272f', '#141820') if quem == 'careca' else ('#2a2733', '#17151d') if quem == 'capuz' else CORES[cor % len(CORES)]
    metal = '#59616f'
    sk = '#d9a078'
    nude = roupa in ('sunga', 'fio_dental')
    arm, fore, leg, shin = (sk, sk, sk, sk) if nude else (metal, metal, pant, metal) if war else (cl, sk if quem != 'capuz' else cl, pant, pant)
    J = lambda n: p[n]
    parts: list[tuple[str, str]] = []
    add = lambda d, c: parts.append((d, c))
    (sx, sy), (qx, qy), (hx, hy) = J('s'), J('q'), J('h')
    an = math.atan2(qy - sy, qx - sx);nx, ny = -math.sin(an), math.cos(an)  # normal do tronco
    lie = pose in ('caido', 'voando')
    if war or quem == 'capuz':
        f = -1
        cape = f'M{sx - 4} {sy - 8}C{sx - 34} {sy + 4} {sx - 50} {sy + 34} {sx - 74 if quem != "capuz" else sx - 34} {qy + 24}C{sx - 50} {qy + 26} {sx - 44} {qy + 40} {sx - 40} {qy + 52}C{sx - 20} {qy + 40} {qx - 8} {qy + 30} {qx + 4} {qy + 4}Z'
        if not lie: add(cape, '#1b1922' if quem == 'capuz' else '#1d357a' if blue else '#6e1018')
    def braco(e, m, dim):
        (ex, ey), (mx, my) = J(e), J(m);add(limb(sx + nx * dim, sy + 5 + ny * dim, ex, ey, 7.4, 5.4), arm);add(limb(ex, ey, mx, my, 5.6, 3.6), fore);add(oval(mx, my, 4.8, 5), metal if war else sk)
    def perna(j, q, dim):
        (jx, jy), (px, py) = J(j), J(q);add(limb(qx + dim, qy, jx, jy, 10.4, 7), leg);add(limb(jx, jy, px, py, 7.2, 4.2), shin)
        if pose == 'voando' or pose == 'caido' or (pose == 'chutando' and q == 'p2') or (pose == 'fugindo' and q == 'p1'):
            t = math.atan2(py - jy, px - jx);c, s = math.cos(t), math.sin(t);up = -1 if pose in ('voando', 'caido') else -1
            q4 = [(0, 5), (8, 6), (11, -14), (5, -15), (-1, -5)] if up else [];add('M' + 'L'.join(f'{px + u * c - v * s:.1f} {py + u * s + v * c:.1f}' for u, v in q4) + 'Z', sk if nude else '#0f0d12' if not war else metal)
        else: add(f'M{px - 6} {py - 4}L{px + 4} {py - 6}Q{px + 17} {py} {px + 19} {py + 5}H{px - 7}Z', sk if nude else '#0f0d12' if not war else metal)
    braco('e1', 'm1', -2);perna('j1', 'p1', -3);perna('j2', 'p2', 3)
    # tronco em V, ombro largo e cintura fina
    A = lambda u, v: (sx + (qx - sx) * v + nx * u, sy + (qy - sy) * v + ny * u)
    pt = [A(15, -.1), A(17, .18), A(12, .72), A(12.5, 1.12), A(-12.5, 1.12), A(-12, .7), A(-17, .2), A(-13, -.14)]
    f = lambda q: f'{q[0]:.1f} {q[1]:.1f}'
    add(f'M{f(pt[0])}Q{f(pt[1])} {f(pt[2])}L{f(pt[3])}L{f(pt[4])}L{f(pt[5])}Q{f(pt[6])} {f(pt[7])}Q{f(A(0, -.3))} {f(pt[0])}Z', sk if nude else cl)
    tilt = {'caido': 80, 'voando': 36, 'chorando': 26, 'gritando': 6, 'fugindo': 8, 'atacando': 8, 'rindo': -16, 'desespero': -8, 'comemorando': -14, 'bebendo': -12, 'chutando': -6}.get(pose, 0)
    head = f'translate({hx} {hy}) rotate({tilt})'
    face = GRITO if boca else FACE
    hs = [(face, sk if not war else metal)]
    ex = ''
    if war:
        hs = [('M-13 20C-18 0 -16 -20 2 -21C16 -20 18 -8 17 4L14 21Q0 27 -13 20Z', metal), ('M8 -23C2 -36 -14 -40 -26 -32C-38 -26 -42 -10 -46 4C-36 -4 -30 -4 -26 2C-24 -8 -18 -14 -12 -16C-6 -20 2 -21 8 -23Z', '#3d6be0' if blue else '#d8202b'), ('M9 -19C18 -20 27 -26 28 -38C34 -28 32 -14 17 -9Z', '#e6dcc2')]
        ex = P('M3 -3L18 -5V1L4 3Z', '#050308') + R(6, -2.4, 9, 2.2, '#ffd27a' if not blue else '#9fd0ff') + S('M2 4L15 7M2 9L14 12M2 14L13 16', '#22252d', 1.6)
    elif quem == 'capuz':
        hs = [('M-17 24C-24 4 -18 -24 4 -25C18 -24 22 -10 18 2L12 24Z', '#2a2733')];ex = P('M4 -14C16 -12 18 2 12 18C4 14 2 0 4 -14Z', '#07060a') + (P('M10 -1l4 0 0 3 -4 0z', '#dfe8ff') if not boca else '')
    else:
        if quem == 'careca':
            ex = P('M-8 -14Q-2 -20 7 -17Q-2 -15 -6 -8Z', '#fff', 'opacity=".75"') + P('M-13 2Q-13 -6 -9 -8L-6 2L-4 14L-10 20Z', '#241812') + P('M-1 8Q4 14 13 ' + ('16' if boca else '12') + 'L13.5 ' + ('19Q11 24 3 21' if boca else '16Q11 20 3 18') + 'L-5 16Z', '#241812')
        else:
            ex = P('M-12 6C-19 -8 -12 -23 3 -23C13 -23 17 -16 15 -10Q6 -13 1 -9L-1 0L-5 2L-6 12Z', ('#1a1216', '#3a2416', '#120f18', '#4a3018', '#241420')[cor % 5])
        ex += P('M7.5 -4.6L13 -5.6L12 -1.8L8 -1.6Z', '#fff') + R(10.4, -4.4, 1.9, 2.6, '#0a0508') + S('M6 ' + ('-8L13.5 -5.6' if pose in ('gritando', 'atacando', 'chutando') else '-6.5L13 -9.4' if pose in ('desespero', 'chorando', 'voando', 'fugindo') else '-8L13 -8'), '#120a0c', 2.1)
        if boca: ex += P('M15 7L7 9.5L6 12L13.4 18.2Z', '#4a0a12') + S('M8 9.6L14.4 7.6', '#fff', 1.6)
        ex += S('M-4 -2Q-8 0 -5 5', '#8a5a3e', 1.6, .8)
    def lum(c):  # luz de cima: a sombra é a própria cor, mais escura, e não preto
        q = [int(c[i:i + 2], 16) for i in (1, 3, 5)];d = '#' + ''.join(f'{int(v * .42 + g * .58):02x}' for v, g in zip(q, (14, 11, 20)))
        return lin([(0, c, 1), (.45, c, 1), (1, d, 1)], .3, 1)
    paths = lambda: ''.join(f'<path d="{d}"/>' for d, _c in parts)
    hp = ''.join(f'<path d="{d}"/>' for d, _c in hs)
    o = ''
    for c, dx in((luz[1], 2.3), (luz[0], -2.3)):
        dx = -dx if vira else dx
        o += f'<g fill="{c}" transform="translate({dx} -1)">{paths()}<g transform="{head}">{hp}</g></g>'
    def pinta(ls): return ''.join(f'<path d="{d}" fill="{lum(c)}" stroke="#07050a" stroke-width=".9" stroke-opacity=".7"/>' for d, c in ls)
    o += pinta(parts)
    if war: o += S(f'M{f(A(-11, .3))}Q{f(A(0, .42))} {f(A(11, .3))}M{f(A(-10, .62))}Q{f(A(0, .7))} {f(A(10, .62))}', '#120c12', 1.8, .8) + f'<circle cx="{A(0, .3)[0]:.1f}" cy="{A(0, .3)[1]:.1f}" r="3.4" fill="{GOLD}"/>'
    if roupa == 'sunga': o += P(f'M{f(A(12.8, .86))}L{f(A(-12.8, .86))}L{f(A(-14, 1.36))}L{f(A(0, 1.2))}L{f(A(14, 1.36))}Z', '#ff3f8e')
    if roupa == 'fio_dental': o += S(f'M{f(A(12.6, .93))}Q{f(A(0, 1.03))} {f(A(-12.6, .93))}', '#ff2f86', 3.4) + S(f'M{f(A(2, 1.0))}L{f(A(1, 1.34))}', '#ff2f86', 3) + P(f'M{f(A(6, .98))}L{f(A(-3, .98))}L{f(A(1, 1.3))}Z', '#ff2f86')
    cabeca = f'<g transform="{head}">{pinta(hs)}{ex}</g>'
    if pose != 'desespero': o += cabeca
    if pose == 'chorando': o += ''.join(P(f'M{hx + 12 + i * 3} {hy + 12 + i * 15}q5 7 0 11q-5 -4 0 -11z', '#9fdcff') for i in range(3))
    if pose in ('desespero', 'fugindo'): o += ''.join(P(f'M0 -5q4 6 0 9q-4 -3 0 -9z', '#9fdcff', f'transform="translate({hx + dx} {hy + dy}) rotate({r})"') for dx, dy, r in((-26, -16, -50), (24, -26, 40), (-20, -30, -20)))
    mark = len(parts);braco('e2', 'm2', 3)
    o += f'<g fill="{luz[0] if not vira else luz[1]}" transform="translate({2 if vira else -2} -1)">' + ''.join(f'<path d="{d}"/>' for d, _ in parts[mark:]) + '</g>' + pinta(parts[mark:])
    if pose == 'desespero': o += cabeca + ''.join(f'<path d="{oval(u, v, 6.4, 4.6)}" fill="{metal if war else sk}" stroke="#07050a" stroke-width=".9"/>' for u, v in (J('m1'), J('m2')))  # mãos por cima, rosto livre
    mx, my = J('m2')
    if pose in ('gritando', 'rindo'): o += P(f'M{mx} {my - 3}L{mx + 12} {my - 3.4}Q{mx + 13} {my - 1} {mx + 12} {my}L{mx} {my + 3}Z', sk if not war else metal)
    if pose == 'mandando_a_real': o += P(f'M{mx - 3} {my}L{mx - 2} {my - 13}Q{mx} {my - 15} {mx + 2} {my - 13}L{mx + 3} {my}Z', sk if not war else metal)
    if pose == 'atacando': o += sword(f'translate({mx} {my}) rotate(66) scale(.86)', 92, l=luz[0])
    if pose == 'selfie': o += f'<g transform="translate({mx + 2} {my - 11}) rotate(12)">' + R(-7, -13, 14, 25, '#0a0a10', 'rx="2.4"') + R(-5.4, -11, 10.8, 20, '#d5f1ff') + '</g>' + glow(mx + 2, my - 12, 34, '#bfe9ff', .6)
    if pose == 'bebendo': o += f'<g transform="translate({mx + 4} {my - 5}) rotate(-52)">' + R(-7, -13, 15, 22, '#f0a02c', 'rx="1.6"') + P('M-9 -13Q-9 -21 0 -20Q9 -22 10 -13Z', '#fff6e2') + S('M-7 -7h-6v11h6', '#ffd58a', 2.4) + '</g>'
    return f'<g transform="translate({x} {y}) scale({-k if vira else k} {k})">{o}</g>'


# ------------------------------------------------------------ objetos
def fogo(x, y, k=1.0):
    return f'<g transform="translate({x} {y}) scale({k})">' + ''.join(f'<g filter="url(#b2)">{P(d, c)}</g>' for d, c in(('M-46 0C-76 -56 -28 -78 -34 -136C0 -112 -8 -82 10 -102C22 -124 16 -146 32 -162C38 -120 70 -96 52 -44C48 -18 34 -6 22 0Z', '#ff5a1f'), ('M-28 0C-44 -36 -14 -54 -16 -86C6 -64 4 -50 16 -62C28 -40 32 -20 16 0Z', '#ffc04a'), ('M-14 0C-22 -22 -6 -30 -6 -46C8 -32 10 -18 4 0Z', '#fff2c0'))) + '</g>'
def o_servidor(x, t):
    o = R(x - 42, 70, 84, 178, '#0a0e13') + S(f'M{x - 42} 70H{x + 42}V248', '#ff9a4a', 2.4, .9) + ''.join(R(x - 35, 78 + k * 21, 70, 16, '#141b22') + f'<circle cx="{x - 27}" cy="{86 + k * 21}" r="2.6" fill="{RED}"/>' + S(f'M{x - 17} {86 + k * 21}h44', '#2a3640', 2.4) for k in range(8))
    return glow(x, 40, 170, '#ff6a1f', .95) + fogo(x, 76, .82) + o + S(f'M{x - 16} 98l12 22 -14 12 20 26 -8 22', '#ffe9a0', 2.6) + sparks(36, x - 110, -10, 220, 220, '#ffb84a', 6)
def o_bau(x, t):
    o = glow(x, 190, 170, '#ffb52e', .9) + lit(f'M{x - 62} 188Q{x - 58} 146 {x} 144Q{x + 58} 146 {x + 62} 188Z', lin([(0, '#6b3f1c', 1), (1, '#2a1508', 1)]), GOLD, GOLD, 2.4);rd = random.Random(4)
    for _ in range(46): u = (rd.random() + rd.random() - 1) * 56;v = 196 - rd.random() * 26 + abs(u) * .2;o += f'<ellipse cx="{x + u:.0f}" cy="{v:.0f}" rx="8" ry="4.4" fill="{rd.choice(["#ffd25a", "#f5b52e", "#ffe79a"])}" stroke="#8a560f"/>'
    return o + lit(f'M{x - 60} 200H{x + 60}L{x + 54} 248H{x - 54}Z', lin([(0, '#7a4920', 1), (1, '#2b1608', 1)]), GOLD, GOLD, 2.4) + ''.join(R(x + q, 199, 10, 49, '#c98a2c') for q in(-46, 36)) + R(x - 11, 196, 22, 20, '#ffd97a', 'rx="3"') + sparks(24, x - 80, 60, 160, 130, '#ffe9a0', 3)
def o_dragao(x, t):
    dr = ['M300 260C260 190 220 178 170 176C130 172 104 150 92 118C84 96 66 88 46 92L22 104L-24 112L-32 122L0 128L-20 138L-14 146L30 146C46 152 52 170 56 192C64 232 92 256 130 262Z', 'M52 92L72 58L80 92ZM76 92L104 62L102 104Z', 'M96 116L118 100L112 130ZM110 142L136 128L128 156ZM134 162L164 148L154 174Z']
    wing = ['M140 178C124 110 140 40 200 -40C220 -10 260 -30 320 -60V210C290 160 260 170 248 196C236 164 208 160 194 184C180 164 158 162 140 178Z']
    o = a.sil(wing, '#ff9a4a', None, '#2a0a10', 3) + a.sil(dr, '#ffb35a', None, '#12050a', 3) + S('M100 140C110 168 140 186 180 188M72 118C80 150 92 176 120 196', '#5a1712', 3, .8) + f'<g filter="url(#b2)">{P("M34 106L54 102L46 112Z", "#ffe066")}</g>'
    for d, c, b in(('M-16 130C-70 120 -110 140 -150 156C-176 168 -196 186 -206 206C-160 200 -120 210 -90 196C-56 184 -36 158 -16 140Z', '#ff4a12', 5), ('M-18 132C-64 130 -96 148 -130 164C-156 176 -172 188 -184 200C-146 194 -116 196 -92 184C-60 172 -34 152 -18 138Z', '#ff9a24', 2), ('M-20 133C-56 136 -84 152 -112 166C-134 176 -148 184 -158 194C-128 188 -106 186 -86 176C-60 164 -34 148 -20 137Z', '#fff0b0', 2)): o += f'<g filter="url(#b{b})">{P(d, c)}</g>'
    return f'<g transform="translate({x - 20} 0)">{o}</g>'
def o_coroa(x, t):
    return glow(x, 170, 150, '#ffd36a', .9) + lit(f'M{x - 34} 206H{x + 34}L{x + 26} 248H{x - 26}Z', lin([(0, '#8f121b', 1), (1, '#3a060a', 1)]), GOLD, GOLD, 2.4) + lit(f'M{x - 42} 204L{x - 50} 158L{x - 24} 180L{x} 144L{x + 24} 180L{x + 50} 158L{x + 42} 204Q{x} 214 {x - 42} 204Z', lin([(0, '#fff0b0', 1), (.5, '#f2b32e', 1), (1, '#8a560f', 1)]), '#fff', '#7a4a0c', 2.2) + ''.join(f'<circle cx="{x + u}" cy="{v}" r="4.6" fill="{c}" stroke="#7a4a0c"/>' for u, v, c in((-50, 156, '#ff4a4a'), (0, 142, '#5fc8ff'), (50, 156, '#ff4a4a')))
def o_porta(x, t):
    return glow(x, 150, 200, '#ff9a3a', .8) + P(f'M{x - 60} 250V110Q{x - 60} 48 {x} 48Q{x + 60} 48 {x + 60} 110V250Z', '#07050a') + P(f'M{x - 48} 250V112Q{x - 48} 60 {x} 60Q{x + 48} 60 {x + 48} 112V250Z', lin([(0, '#ff9a3a', 1), (.6, '#ffd98a', 1), (1, '#fff3cf', 1)]))
def o_parede(x, t):
    rd = random.Random(3);o = f'<g>'
    for r in range(10):
        for c in range(3): u = x - 70 + c * 56 + (28 if r % 2 else 0);o += R(u, 248 - (r + 1) * 27, 54, 25, rd.choice(['#5a2a26', '#66322b', '#4c2320'])) + S(f'M{u} {248 - (r + 1) * 27}h54', '#a05a40', 1.4, .8)
    return o + '</g>' + S(f'M{x - 40} 172l20 -20 -8 -30 22 -16M{x - 28} 152l24 10 10 28', '#120608', 4)
def o_celular(x, t):
    o = glow(x, 128, 170, '#bfe4ff', .7) + f'<g transform="rotate(-5 {x} 130)">' + R(x - 58, 14, 116, 226, '#0a0b10', 'rx="14"') + f'<rect x="{x - 58}" y="14" width="116" height="226" rx="14" fill="none" stroke="#dff3ff" stroke-width="2.4"/>' + R(x - 50, 26, 100, 202, '#0b141a', 'rx="6"') + R(x - 50, 26, 100, 22, '#1f2c34') + f'<circle cx="{x - 38}" cy="37" r="6.4" fill="#6a7f8c"/>' + R(x - 27, 34, 46, 5, '#9fb0ba')
    rd = random.Random(len(t or 'x'));y = 56
    big = (t or '').strip()
    for i in range(5):
        w = rd.randint(46, 78);me = i % 3 == 1;o += R(x + 44 - w if me else x - 44, y, w, 18, '#075e54' if me else '#202c33', 'rx="5"') + S(f'M{(x + 44 - w if me else x - 44) + 7} {y + 9}h{w - 22}', '#c8d6dc', 2.4, .7);y += 25
    if big:
        s = 40
        while a.wid(big, 'Anton', s) > 92 and s > 17: s -= 1
        o += R(x - 50, 178, 100, 46, RED) + T(x, 201 + s * .36, big, s, 'Anton', '#fff', 'middle')
    return o + '</g>'
def o_placa(x, t):
    s = 34;t = (t or '').strip() or '!'
    while a.wid(t, 'Anton', s) > 128 and s > 16: s -= 1
    return R(x - 5, 150, 10, 98, '#3a2412') + f'<g transform="rotate(-3 {x} 130)">' + lit(f'M{x - 76} 98H{x + 76}V162H{x - 76}Z', lin([(0, '#8a5a2c', 1), (1, '#4a2c12', 1)]), GOLD, GOLD, 2.6) + S(f'M{x - 74} 118H{x + 74}M{x - 74} 142H{x + 74}', '#3a2210', 1.6, .7) + T(x, 130 + s * .37, t, s, 'Anton', '#fff2d8', 'middle') + '</g>'
def o_coracao(x, t):
    return f'<g transform="translate({x - 104} 60) scale(.4)">' + glow(260, 120, 340, '#ff2f6a', .8) + lit('M260 236C150 170 128 110 146 64C166 18 232 16 260 66C288 16 354 18 374 64C392 110 370 170 260 236Z', lin([(0, '#ff5a7f', 1), (.5, '#b3123c', 1), (1, '#3d0416', 1)]), '#ffd0dc', '#ff8aa6', 7) + P('M262 60L236 104L274 132L244 170L266 200L256 240L280 196L258 170L290 130L252 102L272 66Z', '#0a0208') + '</g>'
def o_caveira(x, t):
    sk = ['..XXXXXXX..', '.XXXXXXXXX.', 'XXXXXXXXXXX', 'XX..XXX..XX', 'XX..XXX..XX', 'XXXXX.XXXXX', '.XXXX.XXXX.', '..XXXXXXX..', '..X.X.X.X..', '..X.X.X.X..']
    o = glow(x, 130, 170, '#1fdc6a', .6) + R(x - 82, 52, 164, 118, '#0b120e', 'rx="6"') + R(x - 75, 59, 150, 104, '#04200f') + P(f'M{x - 18} 170H{x + 18}L{x + 26} 248H{x - 26}Z', '#0b120e')
    for dx, c, q in((-3, '#ff2f4a', .8), (3, '#2fd0ff', .8), (0, '#d8ffe6', 1)): o += f'<g opacity="{q}">' + ''.join(R(x - 46 + i * 8.4 + dx, 69 + j * 8.4, 8.7, 8.7, c) for j, row in enumerate(sk) for i, v in enumerate(row) if v == 'X') + '</g>'
    return o
def o_caidos(x, t): return body(x - 50, 240, .7, -8) + body(x + 34, 244, .72, 12) + shield(x - 6, 236, .56, -28, '#1c2f6e', '#6f97ff') + sword(f'translate({x + 76} 206) rotate(190) scale(.8)', 74) + sword(f'translate({x - 92} 210) rotate(168) scale(.8)', 70) + flag(x + 8, 246, 96, '#24408c', .6, '#7fa2ff', 12)
OBJETOS = {'nenhum': (None, 'sem objeto'), 'servidor_em_chamas': (o_servidor, 'servidor pegando fogo, caiu'), 'bau_de_ouro': (o_bau, 'dinheiro, venda, prêmio'), 'dragao': (o_dragao, 'boss, monstro, perigo'), 'coroa': (o_coroa, 'vitória, líder, campeão'),
           'porta': (o_porta, 'saída, expulsão'), 'parede': (o_parede, 'parede, muro'), 'celular': (o_celular, 'mensagem, áudio, flood, foto, call'), 'placa': (o_placa, 'uma placa com uma palavra curta'), 'coracao_partido': (o_coracao, 'namoro, fora, ex'),
           'tela_de_bug': (o_caveira, 'bug, vírus, erro'), 'derrotados': (o_caidos, 'a guild que perdeu, no chão')}
QUEM = {'careca': 'o Careca / DEV', 'guerreiro': 'jogador de armadura vermelha (Red)', 'guerreiro_azul': 'jogador de armadura azul (Blue)', 'capuz': 'alguém misterioso, triste ou que foi embora', 'pessoa': 'pessoa comum'}
ROUPAS = ('', 'sunga', 'fio_dental')


def balao(x, y, texto, tx, ty, wmax=190, s=21, lado=1):
    """Fala de verdade, com o rabinho apontando para a boca."""
    from . import _bal
    ls = _bal(texto, 'SemiBold', s, wmax - 30)
    while len(ls) > 3 and s > 16: s -= 1;ls = _bal(texto, 'SemiBold', s, wmax - 30)
    ls = ls[:4];w = max(a.wid(t, 'SemiBold', s) for t in ls) + 30;h = len(ls) * s * 1.14 + 19
    x = x - wmax / 2 if lado > 0 else x + wmax / 2 - w;b = y + h;ty = max(ty, b + 9);cx = x + 24 if lado > 0 else x + w - 24
    sh = f'M{x + 13} {y}H{x + w - 13}Q{x + w} {y} {x + w} {y + 13}V{b - 13}Q{x + w} {b} {x + w - 13} {b}H{cx + 9:.1f}L{tx:.1f} {ty:.1f}L{cx - 9:.1f} {b}H{x + 13}Q{x} {b} {x} {b - 13}V{y + 13}Q{x} {y} {x + 13} {y}Z'
    o = P(sh, '#05040a', 'transform="translate(3 4)" opacity=".5"') + P(sh, '#fffaf0') + S(sh, '#0a080c', 2.2)
    for i, t in enumerate(ls): o += T(x + w / 2, y + 9 + s * .92 + i * s * 1.14, t, s, 'SemiBold', '#0a080c', 'middle')
    return o


def carimbo(texto, x, y, r=-8, menor=False):
    s = 32 if menor else 40;w = a.wid(texto, 'Anton', s) + 30
    if w > 210: s = s * 210 / w;w = 210
    return f'<g transform="translate({x} {y}) rotate({r})">' + R(-w / 2, -s * .68, w, s * 1.36, '#0a0508', 'opacity=".55"') + f'<rect x="{-w / 2}" y="{-s * .68}" width="{w}" height="{s * 1.36}" fill="none" stroke="#ff2f3c" stroke-width="5"/>' + T(0, s * .37, texto, s, 'Anton', '#ff3a46', 'middle') + '</g>'


def montar(c: dict, w=520, h=300, foco: float = 520) -> str:
    """c: lugar, pessoas [{quem, pose, fala, roupa}], objeto, texto, carimbo. `foco`: largura visível (quadro estreito aproxima)."""
    o, l1, l2 = LUGARES[c['lugar']][0]()
    ps, ob = c['pessoas'][:2], OBJETOS[c['objeto']][0]
    m = 260;gap = min(118, foco * .27)
    slots = {(1, False): [m], (1, True): [m - gap * .86], (2, False): [m - gap, m + gap * .96], (2, True): [m - gap * 1.05, m + gap * .7]}[(len(ps), bool(ob))]
    ox = m + gap * (.84 if len(ps) == 1 else .02)
    if ob and len(ps) == 2 and c['objeto'] in ('dragao', 'servidor_em_chamas', 'celular', 'porta', 'parede'): slots, ox = [m - gap * 1.1, m - gap * .05], m + gap * 1.12
    lado_obj = bool(ob) and ox > slots[-1] + 40  # objeto à direita: quem ataca olha para ele
    if c['objeto'] == 'derrotados': slots, ox = ([m] if len(ps) == 1 else [m - gap, m + gap]), m
    big = 1.2 if len(ps) == 1 else 1.12
    if not any(p['fala'] for p in ps): big *= 1.1
    if ob: o += ob(ox, c['texto'])
    draw, talk = '', ''
    for i, p in enumerate(ps):
        x = slots[i];flip = i == 1 and not (lado_obj and p['pose'] in ('atacando', 'fugindo', 'selfie'))
        pose = p['pose'];y = 247
        if pose == 'voando': y, x = 236, x + (10 if not flip else -10)
        luz = (l1, '#ff9a4a' if c['objeto'] == 'servidor_em_chamas' else l2)
        if flip: luz = luz[::-1]
        draw += f'<ellipse cx="{x}" cy="249" rx="{46 if pose != "caido" else 100}" ry="6" fill="#000" opacity=".5"/>' + gente(p['quem'], pose, x, y, big, flip, luz, i * 2 + len(p.get('nome', '')), p['roupa'])
    for i, p in enumerate(ps):
        if p['fala'] and not talk:
            q = POSES[p['pose']][0]['h'];sg = -1 if i == 1 else 1;hx, hy = slots[i] + sg * q[0] * big, 247 + q[1] * big
            lo, hi = m - foco / 2 + 8, m + foco / 2 - 8
            if len(ps) == 2:  # o balão para antes da cabeça do outro
                v = 1 - i;qx = slots[v] + (-1 if v == 1 else 1) * POSES[ps[v]['pose']][0]['h'][0] * big
                if POSES[ps[v]['pose']][0]['h'][1] < -100: lo, hi = (lo, qx - 22) if v == 1 else (qx + 22, hi)
            edge = hx + sg * 27 * big  # começa na frente do rosto, nunca em cima dele
            room = (hi - edge) if sg > 0 else (edge - lo)
            wm = min(216, max(128, room))
            talk = balao(edge + sg * wm / 2, 8, p['fala'], hx + sg * 21 * big, hy + 8 * big, wm, 21, sg)
    o += draw + talk
    if c['carimbo'] and not (ob and c['objeto'] in ('placa',)): 
        solto = len(ps) == 1 and not ob
        o += carimbo(c['carimbo'], *((m + gap * .9, 206) if solto else (m, 208) if talk else (m, 40)), menor=len(ps) == 2)
    return o

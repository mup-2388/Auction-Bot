"""Data-driven Discord graphics. No network, disk writes or invented match data."""
from collections import defaultdict
from io import BytesIO
from functools import lru_cache
from pathlib import Path
import threading

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from mplsoccer import VerticalPitch
from PIL import Image, ImageDraw, ImageFont, ImageOps, ImageChops
import numpy as np

from app.catalog import logo
from app.formations import FORMATIONS

ROOT=Path(__file__).resolve().parent.parent
ASSETS=ROOT/'static'/'assets'
BG='#101017'; PANEL='#1a1a22'; LINE='#383841'; TEXT='#f4f4f8'; MUTED='#b7b5bc'; GOLD='#ffce60'
_DRAW_LOCK=threading.RLock()  # Matplotlib is not thread-safe.


def font(size, display=False):
    return ImageFont.truetype(str(ASSETS/('Anton-Regular.ttf' if display else 'Inter-Variable.ttf')),size)


def fit(draw, text, f, width):
    text=str(text or '—').replace('\n',' ')
    if draw.textlength(text,font=f)<=width:return text
    while text and draw.textlength(text+'…',font=f)>width:text=text[:-1]
    return text+'…'


def text(draw, xy, value, f, color=TEXT, width=None, anchor=None):
    value=fit(draw,value,f,width) if width else str(value)
    draw.text(xy,value,font=f,fill=color,anchor=anchor)


@lru_cache(maxsize=128)
def _crest_asset(club):
    path=logo(club or '')
    if not path:return None
    try:badge=Image.open(ROOT/'static'/path.lstrip('/')).convert('RGBA')
    except (OSError,ValueError):return None
    pixels=np.asarray(badge);visible=pixels[:,:,3]>128
    if np.any(visible) and np.mean(np.max(pixels[:,:,:3],axis=2)[visible]<48)>.97:
        # A monochrome black crest is illegible on a dark surface; use its white variant.
        alpha=badge.getchannel('A');badge=ImageOps.invert(badge.convert('RGB')).convert('RGBA');badge.putalpha(alpha)
        pixels=np.asarray(badge)
    # Dark coloured crests retain their original colours on a light backing.
    needs_backing=bool(np.any(visible) and np.mean(pixels[:,:,:3][visible])<65)
    return badge,needs_backing


def crest(img, club, box):
    asset=_crest_asset(club or '')
    if asset is None:return
    badge,needs_backing=asset
    if needs_backing:
        ImageDraw.Draw(img).ellipse(box,fill='#dedfe2')
        inset=max(2,(box[2]-box[0])//10)
        box=(box[0]+inset,box[1]+inset,box[2]-inset,box[3]-inset)
    badge=ImageOps.contain(badge,(box[2]-box[0],box[3]-box[1]))
    img.paste(badge,(box[0]+(box[2]-box[0]-badge.width)//2,box[1]+(box[3]-box[1]-badge.height)//2),badge)


def png(img):
    output=BytesIO();img.convert('RGB').save(output,format='PNG',optimize=True);output.seek(0);return output


def header(img,title,subtitle=''):
    d=ImageDraw.Draw(img);text(d,(40,25),title.upper(),font(42,True),width=img.width-80)
    if subtitle:text(d,(42,83),subtitle,font(19),MUTED,width=img.width-84)
    d.line((40,120,img.width-40,120),fill=LINE,width=2)


def player_card(player, portrait=None):
    img=Image.new('RGB',(1100,690),BG);d=ImageDraw.Draw(img)
    header(img,'PLAYER PROFILE','FL26 reference snapshot · club and ratings may be out of date')
    d.rounded_rectangle((38,150,410,650),radius=10,fill=PANEL)
    if portrait:
        try:
            face=Image.open(BytesIO(portrait))
            if face.width*face.height>8_000_000:raise ValueError('Image too large')
            face.thumbnail((330,410));face=face.convert('RGBA')
            img.paste(face,(225-face.width//2,610-face.height),face)
        except (OSError,ValueError):portrait=None
    if not portrait:
        silhouette=Image.open(ASSETS/'silhouette.png').convert('RGBA');silhouette=ImageOps.contain(silhouette,(295,370));img.paste(silhouette,(225-silhouette.width//2,610-silhouette.height),silhouette)
    text(d,(60,165),str(player.get('ovr','—')),font(68,True),GOLD)
    text(d,(60,250),player.get('position','—'),font(24,True))
    crest(img,player.get('club'),(315,160,385,230))
    text(d,(450,160),player.get('name','—'),font(42,True),width=605)
    text(d,(451,220),f"{player.get('position') or '—'}  ·  {player.get('country') or '—'}  ·  {player.get('club') or '—'}",font(19),MUTED,width=600)
    text(d,(451,265),f"{(player.get('era') or 'current').upper()}   /   {player.get('id') or '—'}",font(17),GOLD,width=600)
    d.line((450,310,1055,310),fill=LINE,width=2)
    stats=player.get('stats') or {}
    if player.get('position')=='GK':
        full=player.get('all_stats') or {};stats={k:full.get(v) for k,v in [('GKA','GKAwareness'),('CAT','GKCatching'),('CLR','GKClearing'),('REF','GKReflexes'),('RCH','GKReach'),('SPD','Speed')]}
    fields=list(stats.items())[:6]
    for i,(key,value) in enumerate(fields):
        x=450+(i%3)*200;y=344+(i//3)*110
        text(d,(x,y),str(key).upper(),font(18),MUTED);text(d,(x,y+27),str(value if value is not None else '—'),font(34,True))
    text(d,(450,600),player.get('playing_style') or 'Playing style not recorded',font(19),MUTED,width=600)
    return png(img)


def squad_card(manager, players, portraits=None):
    """Actual saved starting slots/formation, plus bench; never fills missing slots."""
    portraits=portraits or {}
    by_id={p['id']:p for p in players};lineup=manager.get('lineup') or [];formation=manager.get('formation') or ''
    spec=FORMATIONS.get(formation);name=manager.get('club') or manager.get('name') or 'Squad'
    img=Image.new('RGB',(1250,1050),BG);d=ImageDraw.Draw(img);header(img,name+' · SQUAD',f"{manager.get('name') or 'Manager'}  ·  {formation or 'Formation not set'}  ·  {len(players)}/16 players")
    crest(img,manager.get('club'),(1150,32,1208,90))
    if spec and len(lineup)==11:
        slots=[slot|{'y':row['y']} for row in sorted(spec['rows'],key=lambda row:row['y'],reverse=True) for slot in row['slots']]
        with _DRAW_LOCK:
            pitch=VerticalPitch(pitch_type='statsbomb',pitch_color='#19382d',line_color='#789b83',linewidth=1.2,pad_top=4,pad_bottom=4,pad_left=4,pad_right=4)
            fig,ax=pitch.draw(figsize=(7.7,8.7));fig.set_facecolor(BG)
            for slot,pid in zip(slots,lineup):
                p=by_id.get(pid,{});x=max(4,min(116,(1-slot['y'])*120));y=max(4,min(76,slot['x']*80))
                pitch.scatter(x,y,ax=ax,s=1050,c='#222b29',edgecolors='#e3ce9d',linewidth=1.3,zorder=3)
                portrait=portraits.get(pid)
                if portrait:
                    try:
                        from matplotlib.offsetbox import AnnotationBbox, OffsetImage
                        face=Image.open(BytesIO(portrait))
                        if face.width*face.height>8_000_000:raise ValueError('Image too large')
                        face=ImageOps.fit(face.convert('RGBA'),(80,80),centering=(.5,.25));mask=Image.new('L',(80,80));ImageDraw.Draw(mask).ellipse((0,0,79,79),fill=255);face.putalpha(ImageChops.multiply(face.getchannel('A'),mask))
                        ax.add_artist(AnnotationBbox(OffsetImage(face,zoom=.38),(y,x),frameon=False,zorder=4))
                        pitch.annotate(str(p.get('ovr','—')),(x+4,y+4),ax=ax,ha='center',va='center',fontsize=7,color=GOLD,weight='bold',zorder=5,bbox={'facecolor':'#222b29','edgecolor':'none','boxstyle':'round,pad=.15'})
                    except (OSError,ValueError):portrait=None
                if not portrait:pitch.annotate(str(p.get('ovr','—')),(x,y),ax=ax,ha='center',va='center',fontsize=10,color=GOLD,weight='bold',zorder=4)
                surname=str(p.get('name') or 'Unavailable').split()[-1][:17]
                pitch.annotate(surname,(x-5.5,y),ax=ax,ha='center',va='center',fontsize=8,color=TEXT,weight='bold',zorder=4)
            buffer=BytesIO();fig.savefig(buffer,format='png',dpi=120,facecolor=fig.get_facecolor(),bbox_inches='tight',pad_inches=.05);plt.close(fig)
        buffer.seek(0);pitch_img=Image.open(buffer).convert('RGB');pitch_img=ImageOps.contain(pitch_img,(820,860));img.paste(pitch_img,(35+(820-pitch_img.width)//2,155))
    else:
        d.rounded_rectangle((40,155,840,1000),radius=8,fill=PANEL)
        title='FORMATION UNAVAILABLE' if len(lineup)==11 else 'LINEUP NOT SAVED'
        detail='The saved formation could not be displayed.' if len(lineup)==11 else 'Set the starting XI on the website.'
        text(d,(440,495),title,font(35,True),MUTED,anchor='mm')
        text(d,(440,550),detail,font(20),MUTED,anchor='mm')
    d.line((865,160,865,1000),fill=LINE,width=2)
    if len(lineup)==11:
        text(d,(895,160),'BENCH',font(27,True),GOLD)
        bench=[p for p in players if p['id'] not in lineup]
        if not bench:text(d,(895,215),'No bench recorded',font(19),MUTED)
        for i,p in enumerate(bench[:5]):
            y=215+i*112;text(d,(895,y),p.get('name','—'),font(20),width=285)
            text(d,(895,y+32),f"{p.get('position') or '—'}  ·  {p.get('ovr') if p.get('ovr') is not None else '—'} OVR",font(16),MUTED)
            d.line((895,y+80,1208,y+80),fill=LINE,width=1)
    else:
        text(d,(895,160),'OWNED PLAYERS',font(27,True),GOLD)
        if not players:text(d,(895,215),'No players recorded',font(19),MUTED)
        for i,p in enumerate(players[:16]):
            y=212+i*39;text(d,(895,y),p.get('name','—'),font(17),width=215)
            text(d,(1208,y),str(p.get('ovr') if p.get('ovr') is not None else '—'),font(17),GOLD,anchor='ra')
    text(d,(895,855),'BUDGET',font(17),MUTED);text(d,(895,885),f"{manager.get('budget',0):,}M",font(35,True),GOLD)
    return png(img)


def team_name(managers,uid):
    m=managers.get(uid) or {};return m.get('club') or m.get('name') or 'Team unavailable'


def fixture_result(f):
    if f.get('status')=='scheduled':return 'vs'
    a=f.get('home_goals');b=f.get('away_goals')
    if a is None or b is None:return 'LIVE' if f.get('status')=='live' else '—'
    result=f'{a} – {b}'
    if f.get('home_penalties') is not None and f.get('away_penalties') is not None:result+=f"  ({f['home_penalties']}–{f['away_penalties']} pens)"
    return result


def fixtures_card(fixtures, managers, heading='FIXTURES'):
    rows=fixtures[:16];img=Image.new('RGB',(1200,max(330,160+len(rows)*76)),BG);d=ImageDraw.Draw(img);header(img,heading,'Recorded fixtures and results')
    if not rows:text(d,(40,165),'No fixtures for this selection.',font(22),MUTED)
    for i,f in enumerate(rows):
        y=150+i*76;home=team_name(managers,f.get('home'));away=team_name(managers,f.get('away'))
        crest(img,home,(42,y+5,84,y+47));crest(img,away,(1116,y+5,1158,y+47))
        text(d,(98,y+9),home,font(20),width=350);text(d,(1100,y+9),fit(d,away,font(20),350),font(20),anchor='ra')
        text(d,(600,y+5),fixture_result(f),font(22,True),GOLD,anchor='ma');text(d,(600,y+40),f"{f.get('stage') or 'Match'}{(' · Group '+f['group']) if f.get('group') else ''}  ·  {str(f.get('status') or '').upper()}",font(13),MUTED,anchor='ma')
        d.line((42,y+64,1158,y+64),fill=LINE,width=1)
    return png(img)


def standings_card(rows, managers, title='STANDINGS'):
    rows=rows[:32];img=Image.new('RGB',(1120,max(320,190+len(rows)*58)),BG);d=ImageDraw.Draw(img);header(img,title,'Recorded league results')
    for x,label in [(50,'#'),(116,'CLUB'),(670,'P'),(745,'W'),(810,'D'),(875,'L'),(945,'GD'),(1045,'PTS')]:text(d,(x,143),label,font(16),MUTED,anchor='ma' if x>600 else None)
    if not rows:text(d,(45,190),'No standings available.',font(22),MUTED)
    for i,r in enumerate(rows):
        y=180+i*58;name=team_name(managers,r.get('manager_id'));text(d,(50,y+4),str(i+1),font(19),MUTED);crest(img,name,(82,y,118,y+36));text(d,(130,y+5),name,font(19),width=490)
        for x,value in [(670,r.get('played',0)),(745,r.get('wins',0)),(810,r.get('draws',0)),(875,r.get('losses',0)),(945,r.get('gf',0)-r.get('ga',0)),(1045,r.get('points',0))]:text(d,(x,y+4),str(value),font(19),GOLD if x==1045 else TEXT,anchor='ma')
        d.line((45,y+48,1075,y+48),fill=LINE,width=1)
    return png(img)


def leaders_card(rows, managers, players, metric, partial=False):
    """Top recorded player contributions; no scores or players are inferred."""
    rows=rows[:10];names={p['id']:p.get('name') or p['id'] for p in players}
    img=Image.new('RGB',(1200,max(330,220+len(rows)*82)),BG);d=ImageDraw.Draw(img)
    subtitle='Recorded contributions' + (' · some older match records are incomplete' if partial else '')
    header(img,metric.upper()+' LEADERS',subtitle)
    text(d,(50,145),'#',font(16),MUTED);text(d,(135,145),'PLAYER',font(16),MUTED)
    text(d,(720,145),'CLUB',font(16),MUTED);text(d,(1135,145),metric.upper(),font(16),MUTED,anchor='ra')
    if not rows:text(d,(50,205),'No recorded contributions yet.',font(22),MUTED)
    for i,row in enumerate(rows):
        y=193+i*82;club_name=team_name(managers,row.get('manager_id'));name=names.get(row.get('player_id'),row.get('player_id') or 'Player unavailable')
        text(d,(50,y+10),f'{i+1:02}',font(24,True),GOLD if i==0 else MUTED)
        text(d,(135,y+8),name,font(23),width=500)
        crest(img,club_name,(720,y+1,764,y+45));text(d,(775,y+9),club_name,font(20),width=230)
        text(d,(1135,y+3),str(row.get('value','—')),font(29,True),GOLD,anchor='ra')
        d.line((45,y+65,1155,y+65),fill=LINE,width=1)
    return png(img)


def bracket_card(fixtures, managers):
    rounds=defaultdict(list)
    for f in fixtures:
        if f.get('stage')=='Knockout' and type(f.get('round')) is int:rounds[f['round']].append(f)
    keys=sorted(rounds)
    if not keys:
        img=Image.new('RGB',(1000,300),BG);header(img,'KNOCKOUT BRACKET');text(ImageDraw.Draw(img),(40,160),'No knockout fixtures have been created yet.',font(21),MUTED);return png(img)
    n=len(rounds[keys[0]])
    if n<1 or n>16 or n&(n-1):
        # An irregular history cannot safely imply bracket connections.
        return fixtures_card([f for key in keys for f in rounds[key]],managers,'KNOCKOUT FIXTURES')
    levels=n.bit_length();columns=2*levels-1;boxw=300;gap=42;pad=42;boxh=94;step=124
    width=max(760,pad*2+columns*boxw+(columns-1)*gap);half=max(1,n//2);height=200+half*step+35
    img=Image.new('RGB',(width,height),BG);d=ImageDraw.Draw(img)
    header(img,'KNOCKOUT BRACKET','Recorded fixtures · undrawn rounds are marked awaiting teams')
    base=keys[0];center=levels-1
    def card_xy(level,index):
        if level==levels-1:return ((width-boxw)//2 if columns==1 else pad+center*(boxw+gap)),200+(half*step-boxh)//2
        count=n//(2**(level+1));side=index//count;local=index%count
        col=level if side==0 else columns-1-level
        y=200+int((local+.5)*step*(2**level)-boxh/2)
        return pad+col*(boxw+gap),y
    def valid_connection(level,index,parent):
        # Existing parents must agree with recorded winners, or no connector is implied.
        earlier=rounds.get(base+level,[]);later=rounds.get(base+level+1,[])
        if parent>=len(later):return True
        if index>=len(earlier):return False
        child=earlier[index];par=later[parent]
        return child.get('status')=='finished' and child.get('winner')==par.get('home' if index%2==0 else 'away')
    # Fine connectors describe the server's established ordering, never a guessed winner.
    for level in range(levels-1):
        count=n//(2**level)
        for index in range(count):
            parent=index//2
            if not valid_connection(level,index,parent):continue
            x,y=card_xy(level,index);px,py=card_xy(level+1,parent)
            start=x+boxw if px>x else x;end=px if px>x else px+boxw;mid=(start+end)//2
            d.line((start,y+boxh//2,mid,y+boxh//2,mid,py+boxh//2,end,py+boxh//2),fill='#5d5a59',width=2)
    for col in range(columns):
        level=col if col<=center else columns-1-col
        label='FINAL' if level==levels-1 else f'ROUND {base+level}'
        text(d,((width-boxw)//2 if columns==1 else pad+col*(boxw+gap),150),label,font(20,True),GOLD if level==levels-1 else MUTED)
    for level in range(levels):
        count=n//(2**level);actual=rounds.get(base+level,[])
        for index in range(count):
            x,y=card_xy(level,index);d.rounded_rectangle((x,y,x+boxw,y+boxh),radius=5,fill=PANEL)
            if index>=len(actual):
                text(d,(x+14,y+31),'Awaiting teams',font(17),MUTED,width=boxw-28);continue
            f=actual[index]
            for j,uid in enumerate((f.get('home'),f.get('away'))):
                yy=y+6+j*42;name=team_name(managers,uid);crest(img,name,(x+8,yy,x+38,yy+30))
                text(d,(x+47,yy+3),name,font(17),width=190)
                score=f.get('home_goals' if j==0 else 'away_goals');pen=f.get('home_penalties' if j==0 else 'away_penalties')
                label=str(score) if score is not None else '—'
                if score is not None and pen is not None:label+=f' ({pen})'
                text(d,(x+boxw-12,yy+3),label,font(16),GOLD if uid==f.get('winner') else TEXT,anchor='ra')
    return png(img)


def list_card(title, lines):
    # Kept for callers outside the bot; data is drawn without truncating the list.
    lines=list(lines)[:32];img=Image.new('RGB',(1000,max(270,150+len(lines)*55)),BG);d=ImageDraw.Draw(img);header(img,title)
    for i,line in enumerate(lines):text(d,(42,140+i*55),line,font(20),width=916)
    return png(img)

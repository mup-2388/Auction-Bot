"""Discord graphics; generated on demand, never per bid."""
from io import BytesIO
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from mplsoccer import VerticalPitch


def squad_card(club, players):
    pitch=VerticalPitch(pitch_type='statsbomb', pitch_color='#19372c', line_color='#87a891', linewidth=1.3)
    fig,ax=pitch.draw(figsize=(7,9)); fig.set_facecolor('#14141b')
    fig.suptitle(f'{club.upper()} · STARTING XI', color='#ffce60',fontsize=20,weight='bold',y=.98)
    coords=[(8,40),(28,8),(26,28),(26,52),(28,72),(52,18),(48,40),(52,62),(82,12),(88,40),(82,68)]
    for i,(x,y) in enumerate(coords):
        pitch.scatter(x,y,ax=ax,s=650,c='#ffce60',edgecolors='#f4f4f8',linewidth=1.5,zorder=3)
        label = players[i]['name'].split()[-1] if i<len(players) else '—'
        pitch.annotate(label[:15],(x,y),ax=ax,ha='center',va='center',fontsize=7,color='#15151a',weight='bold',zorder=4)
    buf=BytesIO();fig.savefig(buf,format='png',dpi=130,facecolor=fig.get_facecolor(),bbox_inches='tight');plt.close(fig);buf.seek(0);return buf


def list_card(title, lines):
    """Simple high-contrast image matching the website's dark and gold palette."""
    from PIL import Image, ImageDraw, ImageFont
    from pathlib import Path
    font_path=Path(__file__).resolve().parent.parent/'static/assets/Anton-Regular.ttf'
    image=Image.new('RGB',(1000,max(270,150+len(lines)*55)),'#14141b')
    draw=ImageDraw.Draw(image)
    title_font=ImageFont.truetype(str(font_path),40)
    body_font=ImageFont.truetype(str(font_path),22)
    draw.rectangle((0,0,12,image.height),fill='#ffce60')
    draw.text((42,28),title.upper(),font=title_font,fill='#ffce60')
    draw.line((42,102,958,102),fill='#383845',width=2)
    for i,line in enumerate(lines):
        draw.text((42,120+i*55),str(line)[:70],font=body_font,fill='#f4f4f8')
    output=BytesIO();image.save(output,format='PNG');output.seek(0);return output

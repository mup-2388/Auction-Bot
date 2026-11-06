"""Discord companion. Auction bids and the match simulation remain on the website."""
import asyncio
import os
from io import BytesIO
from urllib.parse import quote
import discord
from discord import app_commands
from discord.ext import commands, tasks
import httpx
from dotenv import load_dotenv
load_dotenv()

TOKEN=os.getenv('DISCORD_TOKEN','')
API=os.getenv('API_BASE_URL','http://127.0.0.1:8000').rstrip('/')
SECRET=os.getenv('INTERNAL_SECRET','')
GUILD_ID=int(os.getenv('DISCORD_GUILD_ID') or '0')
CHANNEL_ID=int(os.getenv('DISCORD_ANNOUNCEMENT_CHANNEL_ID') or '0')
ADMINS={x.strip() for x in os.getenv('ADMIN_IDS','').split(',') if x.strip()}
if not TOKEN or not SECRET or not GUILD_ID:
    raise RuntimeError('Set DISCORD_TOKEN, INTERNAL_SECRET and DISCORD_GUILD_ID for the Discord bot.')
intents=discord.Intents.default(); intents.members=True
bot=commands.Bot(command_prefix='!',intents=intents)

async def get(path):
    async with httpx.AsyncClient(timeout=12) as client:
        r=await client.get(API+path); r.raise_for_status(); return r.json()

async def command(interaction, action, payload={}):
    if not interaction.guild or interaction.guild.id != GUILD_ID: return 'This command is restricted to the event server.'
    async with httpx.AsyncClient(timeout=20) as client:
        r=await client.post(API+'/internal/action/'+action,headers={'x-internal-secret':SECRET},json={'actor':{'id':str(interaction.user.id)},'payload':payload})
        data=r.json()
        if r.status_code>=400: return data.get('error') or data.get('detail') or 'The event service is unavailable.'
        return 'Trade offered: '+data['id'] if action=='trade_offer' and 'id' in data else 'Done.'

async def respond(interaction, action, payload={}):
    await interaction.response.defer(ephemeral=True,thinking=True)
    try: msg=await command(interaction,action,payload)
    except Exception: msg='The event service could not be reached. Try again shortly.'
    await interaction.followup.send(msg,ephemeral=True)

@bot.event
async def on_ready():
    guild=discord.Object(id=GUILD_ID)
    bot.tree.copy_global_to(guild=guild)
    await bot.tree.sync(guild=guild)
    if CHANNEL_ID and not announce.is_running(): announce.start()
    print(f'Connected as {bot.user}',flush=True)

@bot.tree.command(name='register_manager',description='Organizer: register a manager for the event.')
async def register_manager(interaction:discord.Interaction, member:discord.Member):
    await respond(interaction,'register',{'user_id':str(member.id),'name':member.display_name})

@bot.tree.command(name='signup_reactions',description='Organizer: register users who reacted to a message in this channel.')
async def signup_reactions(interaction:discord.Interaction,message_id:str):
    if str(interaction.user.id) not in ADMINS or not interaction.guild or interaction.guild.id != GUILD_ID:
        return await interaction.response.send_message('Organizer access required.',ephemeral=True)
    await interaction.response.defer(ephemeral=True,thinking=True)
    try:
        msg=await interaction.channel.fetch_message(int(message_id)); seen=set(); ok=0; failed=[]
        for reaction in msg.reactions:
            async for user in reaction.users():
                if user.bot or user.id in seen: continue
                seen.add(user.id); member=interaction.guild.get_member(user.id)
                if not member: continue
                result=await command(interaction,'register',{'user_id':str(user.id),'name':member.display_name})
                if result=='Done.': ok+=1
                else: failed.append(member.display_name+': '+str(result))
        await interaction.followup.send(f'Registered {ok} managers.'+(('\n'+'\n'.join(failed[:10])) if failed else ''),ephemeral=True)
    except Exception as exc: await interaction.followup.send('Could not read signup message: '+str(exc),ephemeral=True)

@bot.tree.command(name='draw',description='Organizer: draw one or all clubs for registered managers.')
@app_commands.choices(mode=[app_commands.Choice(name='Draw next',value='one'),app_commands.Choice(name='Draw all',value='all')])
async def draw(interaction:discord.Interaction, mode:app_commands.Choice[str]): await respond(interaction,'draw',{'all':mode.value=='all'})

@bot.tree.command(name='balance',description='See your auction budget.')
async def balance(interaction:discord.Interaction):
    await interaction.response.defer(ephemeral=True)
    try:
        s=await get('/api/state'); m=s['managers'].get(str(interaction.user.id))
        await interaction.followup.send(f"{m['club'] or m['name']}: **{m['budget']:,}M** remaining." if m else 'You are not registered.',ephemeral=True)
    except Exception: await interaction.followup.send('Event service unavailable.',ephemeral=True)

@bot.tree.command(name='squad',description='See your squad and team budget.')
async def squad(interaction:discord.Interaction):
    await interaction.response.defer()
    try:
        s=await get('/api/state'); m=s['managers'].get(str(interaction.user.id))
        if not m: return await interaction.followup.send('You are not registered.',ephemeral=True)
        players=await asyncio.gather(*(get('/api/players/'+quote(pid)) for pid in m['players']))
        embed=discord.Embed(title=f"{m['club'] or m['name']} · Squad",description='\n'.join(f"**{p['name']}** · {p['position']} · {p['ovr']} OVR" for p in players) or 'No signings yet.',color=0xffce60)
        embed.set_footer(text=f"{len(players)}/16 players · {m['budget']:,}M remaining")
        if len(m['lineup']) == 11:
            from app.cards import squad_card
            by_id = {p['id']:p for p in players}
            image = await asyncio.to_thread(squad_card, m['club'] or m['name'], [by_id[p] for p in m['lineup']])
            embed.set_image(url='attachment://squad.png')
            await interaction.followup.send(embed=embed, file=discord.File(image, filename='squad.png'))
        else:
            await interaction.followup.send(embed=embed)
    except Exception as exc:
        print('Squad card failed:',exc,flush=True)
        await interaction.followup.send('Could not load your squad.',ephemeral=True)

@bot.tree.command(name='player',description='Look up a player and detailed attributes.')
async def player(interaction:discord.Interaction, name:str):
    await interaction.response.defer()
    try:
        result=await get('/api/players?q='+quote(name)+'&limit=1')
        if not result['players']: return await interaction.followup.send('No player found.',ephemeral=True)
        p=result['players'][0]; embed=discord.Embed(title=p['name'],description=f"**{p['ovr']} OVR** · {p['position']} · {p['club']}\nPlayer ID: `{p['id']}`\n{p['data_note']}",color=0xffce60)
        if p.get('position')=='GK':
            for key,label in [('GKAwareness','GK Awareness'),('GKCatching','GK Catching'),('GKClearing','GK Clearing'),('GKReflexes','GK Reflexes'),('GKReach','GK Reach'),('Speed','Speed')]:
                value=(p.get('all_stats') or {}).get(key)
                embed.add_field(name=label,value=str(value) if value is not None else 'Unavailable')
        else:
            for k,v in list((p.get('stats') or {}).items())[:6]: embed.add_field(name=k.upper(),value=str(v))
        if p.get('face'): embed.set_thumbnail(url=API+p['face'] if p['face'].startswith('/') else p['face'])
        full=p.get('all_stats') or {}; embed.add_field(name='Detailed attributes',value=' · '.join(f'{k}: {v}' for k,v in full.items())[:1024] or 'Unavailable',inline=False)
        await interaction.followup.send(embed=embed)
    except Exception: await interaction.followup.send('Could not load the player.',ephemeral=True)

@bot.tree.command(name='fixtures',description='View upcoming matches.')
async def fixtures(interaction:discord.Interaction):
    await interaction.response.defer()
    try:
        s=await get('/api/state'); teams=s['managers']; fs=[f for f in s['fixtures'] if f['status']=='scheduled'][:15]
        lines=[f"**{teams[f['home']]['club']}** vs **{teams[f['away']]['club']}** · {f['stage']} {f['round']}" for f in fs]
        from app.cards import list_card
        image=await asyncio.to_thread(list_card,'Upcoming fixtures',[f"{teams[f['home']]['club']} vs {teams[f['away']]['club']} · Round {f['round']}" for f in fs] or ['No scheduled matches.'])
        embed=discord.Embed(title='Upcoming fixtures',description='\n'.join(lines) or 'No scheduled matches.',color=0xffce60)
        embed.set_image(url='attachment://fixtures.png')
        await interaction.followup.send(embed=embed,file=discord.File(image,filename='fixtures.png'))
    except Exception: await interaction.followup.send('Could not load fixtures.',ephemeral=True)

@bot.tree.command(name='table',description='View competition standings.')
async def table(interaction:discord.Interaction):
    await interaction.response.defer()
    try:
        s=await get('/api/state'); lines=[f"**{i+1}. {s['managers'][r['manager_id']]['club']}** · {r['points']} pts · GD {r['gf']-r['ga']:+d}" for i,r in enumerate(s['standings'])]
        from app.cards import list_card
        rows=[f"{i+1}. {s['managers'][r['manager_id']]['club']}   {r['points']} pts   GD {r['gf']-r['ga']:+d}" for i,r in enumerate(s['standings'])]
        image=await asyncio.to_thread(list_card,'Standings',rows or ['No teams yet.'])
        embed=discord.Embed(title='Standings',description='\n'.join(lines) or 'No teams yet.',color=0xffce60);embed.set_image(url='attachment://table.png')
        await interaction.followup.send(embed=embed,file=discord.File(image,filename='table.png'))
    except Exception: await interaction.followup.send('Could not load standings.',ephemeral=True)

@bot.tree.command(name='auction_pause',description='Organizer: pause the current website auction.')
async def auction_pause(interaction:discord.Interaction): await respond(interaction,'pause_auction')
@bot.tree.command(name='auction_resume',description='Organizer: resume the current website auction.')
async def auction_resume(interaction:discord.Interaction): await respond(interaction,'resume_auction')

@bot.tree.command(name='trade',description='Offer a player swap when trading is enabled. Use player IDs from the website.')
async def trade(interaction:discord.Interaction, other:discord.Member, give_id:str, receive_id:str):
    await respond(interaction,'trade_offer',{'other':str(other.id),'give':give_id,'receive':receive_id})

@bot.tree.command(name='accepttrade',description='Accept a pending trade by its ID.')
async def accepttrade(interaction:discord.Interaction, trade_id:str): await respond(interaction,'trade_accept',{'trade_id':trade_id})

@bot.tree.command(name='rejecttrade',description='Reject a pending trade by its ID.')
async def rejecttrade(interaction:discord.Interaction, trade_id:str): await respond(interaction,'trade_reject',{'trade_id':trade_id})

@bot.tree.command(name='trades',description='View your pending trade offers.')
async def trades(interaction:discord.Interaction):
    await interaction.response.defer(ephemeral=True)
    if not interaction.guild or interaction.guild.id != GUILD_ID: return await interaction.followup.send('Use this in the event server.',ephemeral=True)
    try:
        async with httpx.AsyncClient(timeout=12) as client:
            r=await client.get(API+f'/internal/trades/{interaction.user.id}',headers={'x-internal-secret':SECRET});r.raise_for_status();items=r.json()
        lines=[f"`{t['id']}` · <@{t['from']}> offers `{t['give']}` for `{t['receive']}`" for t in items]
        await interaction.followup.send('\n'.join(lines) or 'No pending trades.',ephemeral=True)
    except Exception: await interaction.followup.send('Could not load trades.',ephemeral=True)

@bot.tree.command(name='watch',description='Toggle an auction watchlist player by ID.')
async def watch(interaction:discord.Interaction, player_id:str): await respond(interaction,'watch',{'player_id':player_id})

@tasks.loop(seconds=5)
async def announce():
    # Best-effort notification only; state remains on the website if Discord is offline.
    try:
        s=await get('/api/state'); channel=bot.get_channel(CHANNEL_ID)
        if channel is None: return
        latest=s['activity']
        if not hasattr(announce,'seen'): announce.seen={x['id'] for x in latest}; return
        for event in latest:
            if event['id'] not in announce.seen and event['kind'] in ('sold','unsold','match','champion','draw'):
                await channel.send(event['text'],allowed_mentions=discord.AllowedMentions.none())
            announce.seen.add(event['id'])
        announce.seen=set(list(announce.seen)[-500:])
    except Exception as exc: print('Announcement poll failed:',exc,flush=True)

bot.run(TOKEN)

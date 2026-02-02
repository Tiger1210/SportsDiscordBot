import os
import discord
import requests
import logging
from discord.ext import tasks, commands
from discord import app_commands
from dotenv import load_dotenv

# 1. SETUP LOGGING
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s:%(levelname)s:%(name)s: %(message)s',
    handlers=[
        logging.FileHandler('bot.log', encoding='utf-8', mode='a'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger('SoccerBot')

# 2. CONFIG
load_dotenv()
TOKEN = os.getenv('DISCORD_BOT_TOKEN')
GUARDIAN_API_KEY = os.getenv('GUARDIAN_API_KEY')
NUMBER_OF_ARTICLES = 15 # Your global setting

# Ensure IDs are integers
MATCH_CHANNEL_ID = int(os.getenv('MATCH_SCORE_CHANNEL_ID', 0))
DEEP_DIVE_CHANNEL_ID = int(os.getenv('DEEP_DIVE_CHANNEL_ID', 0))

intents = discord.Intents.default()
bot = commands.Bot(command_prefix="!", intents=intents)

# 3. NEWS LOGIC
# Updated: limit now defaults to your global NUMBER_OF_ARTICLES
async def get_soccer_articles(tier="news", limit=NUMBER_OF_ARTICLES):
    tag_map = {
        "scores": "&tag=tone/matchreports",
        "deep_dive": "&tag=tone/analysis,tone/features",
        "news": ""
    }
    
    tag_filter = tag_map.get(tier, "")
    url = (f"https://content.guardianapis.com/search?section=football{tag_filter}"
           f"&api-key={GUARDIAN_API_KEY}&page-size={limit}&show-fields=thumbnail,trailText")
    
    try:
        response = requests.get(url, timeout=10)
        response.raise_for_status()
        data = response.json()
        return data['response']['results']
    except Exception as e:
        logger.error(f"Error fetching {tier} from Guardian: {e}")
        return []

async def post_news_to_discord(tier_label, articles, channel_id):
    channel = bot.get_channel(channel_id)
    if not channel or not articles:
        return

    # Create all embeds
    all_embeds = []
    color = discord.Color.blue() if tier_label == "Deep Dive" else discord.Color.gold()
    
    for art in articles:
        embed = discord.Embed(
            title=art['webTitle'],
            url=art['webUrl'],
            description=art['fields'].get('trailText', 'No summary available.'),
            color=color
        )
        thumb = art['fields'].get('thumbnail')
        if thumb:
            embed.set_thumbnail(url=thumb)
        all_embeds.append(embed)

    # 4. CHUNKING LOGIC (Handles Discord's 10-embed limit)
    # This splits your 15 articles into groups of 10
    for i in range(0, len(all_embeds), 10):
        chunk = all_embeds[i:i + 10]
        header = "📊 **Match Reports & Scores**" if tier_label == "Scores" else "🧠 **Deep Dives & Analysis**"
        
        # Add a part number if we have multiple messages
        if len(all_embeds) > 10:
            header += f" (Part { (i // 10) + 1 })"
            
        await channel.send(header, embeds=chunk)
        
    logger.info(f"Posted {len(all_embeds)} articles to {channel.name}")

# 5. TASKS & EVENTS
@tasks.loop(hours=2)
async def news_loop():
    logger.info("Starting automated news loop.")
    # Now using NUMBER_OF_ARTICLES instead of hardcoded 3
    scores = await get_soccer_articles(tier="scores", limit=NUMBER_OF_ARTICLES)
    await post_news_to_discord("Scores", scores, MATCH_CHANNEL_ID)
    
    analysis = await get_soccer_articles(tier="deep_dive", limit=NUMBER_OF_ARTICLES)
    await post_news_to_discord("Deep Dive", analysis, DEEP_DIVE_CHANNEL_ID)

@bot.event
async def on_ready():
    logger.info(f'Logged in as {bot.user}')
    if not news_loop.is_running():
        news_loop.start()
    await bot.tree.sync()

# 6. SMART SLASH COMMAND
@bot.tree.command(name="soccer_news", description="Get soccer updates")
@app_commands.choices(tier=[
    app_commands.Choice(name="Scores & Match Reports", value="scores"),
    app_commands.Choice(name="Deep Dives & Analysis", value="deep_dive")
])
async def soccer_news(interaction: discord.Interaction, tier: str = None):
    await interaction.response.defer(ephemeral=True)
    
    if tier is None:
        if interaction.channel_id == MATCH_CHANNEL_ID:
            tier = "scores"
        elif interaction.channel_id == DEEP_DIVE_CHANNEL_ID:
            tier = "deep_dive"
        else:
            tier = "news"

    label = "Scores" if tier == "scores" else "Deep Dive"
    target_id = MATCH_CHANNEL_ID if tier == "scores" else DEEP_DIVE_CHANNEL_ID

    # Using global variable here too
    articles = await get_soccer_articles(tier=tier, limit=NUMBER_OF_ARTICLES)
    
    if articles:
        await post_news_to_discord(label, articles, target_id)
        await interaction.followup.send(f"Success! Posted {len(articles)} articles to <#{target_id}>.", ephemeral=True)
    else:
        await interaction.followup.send("No articles found.", ephemeral=True)

if __name__ == "__main__":
    bot.run(TOKEN)
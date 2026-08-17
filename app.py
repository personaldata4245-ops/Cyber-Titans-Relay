import os
import asyncio
from dotenv import load_dotenv
import discord
from discord import app_commands
from discord.ext import commands
from aiohttp import web

load_dotenv()

TOKEN = os.getenv("DISCORD_TOKEN", "").strip()
OWNER_ID_RAW = os.getenv("OWNER_ID", "").strip()
SECRET = os.getenv("RELAY_SECRET", "").strip()
PORT = int(os.getenv("PORT", "10000"))

if not TOKEN:
    raise RuntimeError("DISCORD_TOKEN is missing.")
if not OWNER_ID_RAW:
    raise RuntimeError("OWNER_ID is missing.")
if not SECRET:
    raise RuntimeError("RELAY_SECRET is missing.")

try:
    OWNER_ID = int(OWNER_ID_RAW)
except ValueError:
    raise RuntimeError("OWNER_ID must be your numeric Discord User ID.")

clients = set()
bot = commands.Bot(command_prefix="!", intents=discord.Intents.default())

def is_owner(user_id):
    return user_id == OWNER_ID

async def send_all(payload):
    dead = []
    count = 0
    for ws in list(clients):
        try:
            if ws.closed:
                dead.append(ws)
                continue
            await ws.send_json(payload)
            count += 1
        except Exception:
            dead.append(ws)
    for ws in dead:
        clients.discard(ws)
    return count

@bot.event
async def on_ready():
    synced = await bot.tree.sync()
    print("Logged in as " + str(bot.user))
    print("Synced " + str(len(synced)) + " slash command(s)")
    print("WebSocket relay listening on :" + str(PORT))

@bot.tree.command(name="message", description="Send a message to all connected C# applications.")
@app_commands.describe(text="Message for all users")
async def message_cmd(interaction: discord.Interaction, text: str):
    if not is_owner(interaction.user.id):
        await interaction.response.send_message("❌ Owner only.", ephemeral=True)
        return
    text = text.strip()
    if not text:
        await interaction.response.send_message("❌ Message cannot be empty.", ephemeral=True)
        return
    count = await send_all({"type": "message", "text": text})
    await interaction.response.send_message(
        "✅ Message sent to **" + str(count) + "** connected C# application(s)."
    )

@bot.tree.command(name="update", description="Send an EXE update to all connected C# applications.")
@app_commands.describe(version="New version", link="HTTPS direct EXE download link")
async def update_cmd(interaction: discord.Interaction, version: str, link: str):
    if not is_owner(interaction.user.id):
        await interaction.response.send_message("❌ Owner only.", ephemeral=True)
        return
    version = version.strip()
    link = link.strip()
    if not version or not link.startswith("https://"):
        await interaction.response.send_message(
            "❌ Enter a version and an HTTPS update link.", ephemeral=True
        )
        return
    count = await send_all({"type": "update", "version": version, "url": link})
    await interaction.response.send_message(
        "✅ Update sent to **" + str(count) + "** connected C# application(s).\n"
        "📦 Version: **" + version + "**"
    )

@bot.tree.command(name="status", description="Show connected C# applications.")
async def status_cmd(interaction: discord.Interaction):
    if not is_owner(interaction.user.id):
        await interaction.response.send_message("❌ Owner only.", ephemeral=True)
        return
    await interaction.response.send_message(
        "🟢 Connected C# applications: **" + str(len(clients)) + "**"
    )

async def health(request):
    return web.json_response({"status": "ok", "connected_clients": len(clients)})

async def websocket_handler(request):
    if request.headers.get("X-RELAY-KEY", "") != SECRET:
        return web.json_response({"error": "Unauthorized"}, status=401)

    ws = web.WebSocketResponse(heartbeat=30)
    await ws.prepare(request)
    clients.add(ws)
    print("C# connected. Total:", len(clients))

    try:
        async for msg in ws:
            if msg.type == web.WSMsgType.ERROR:
                break
    finally:
        clients.discard(ws)
        print("C# disconnected. Total:", len(clients))
    return ws

async def start_http():
    app = web.Application()
    app.router.add_get("/", health)
    app.router.add_get("/health", health)
    app.router.add_get("/ws", websocket_handler)

    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", PORT)
    await site.start()

async def main():
    await start_http()
    await bot.start(TOKEN)

if __name__ == "__main__":
    asyncio.run(main())

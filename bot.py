import asyncio
import json
import logging
import os
import subprocess
import sys
from http.client import HTTPException
from pathlib import Path

import discord
from discord import app_commands as app
from discord.ext import tasks

from remote import Stream, Refused, suggest

OFFLINE = (OSError, HTTPException, ValueError, KeyError, TypeError, AttributeError)


class Remote(discord.Client):
    def __init__(self, config):
        super().__init__(intents=discord.Intents(guilds=True, voice_states=True),
                         allowed_mentions=discord.AllowedMentions.none())
        self.server = discord.Object(id=int(config['guild']))
        self.roles = set(map(int, config.get('roles', [])))
        self.streams = {}
        ports = set()
        for row in config['streams']:
            channel, port = int(row['channel']), int(row['port'])
            if channel <= 0 or channel in self.streams or port in ports or not 1024 <= port <= 65535:
                raise ValueError('Each stream needs a unique voice channel and port.')
            ports.add(port)
            self.streams[channel] = Stream(port, config['password'])
        self.tree = app.CommandTree(self)
        for command in (play, queue, skip, previous, pause, nowplaying, skipintro):
            self.tree.add_command(command, guild=self.server)

    async def setup_hook(self):
        await self.tree.sync(guild=self.server)
        self.poll.start()

    @tasks.loop(seconds=1)
    async def poll(self):
        async def tick(stream):
            try:
                await stream.tick()
            except (Refused, *OFFLINE):
                logging.warning('Queue check failed on port %d', stream.port)
        await asyncio.gather(*(tick(s) for s in self.streams.values()))

    def route(self, interaction):
        user = interaction.user
        if interaction.guild_id != self.server.id or not isinstance(user, discord.Member):
            raise Refused('Use this in the configured server.')
        if self.roles and not any(r.id in self.roles for r in user.roles):
            raise Refused('You need a playback role.')
        voice = user.voice
        if not voice or not voice.channel or voice.channel.id not in self.streams:
            raise Refused('Join a configured theater voice channel first.')
        return self.streams[voice.channel.id]


async def choices(i: discord.Interaction, current: str):
    try:
        stream = i.client.route(i)
        items = await asyncio.wait_for(stream.items(), 1.8)
        if i.client.route(i) is stream:
            return [app.Choice(name=x.label, value=x.key) for x in suggest(items, current)]
    except (Refused, *OFFLINE):
        pass
    return []


async def execute(i, episode='', restart=False):
    await i.response.defer(ephemeral=True, thinking=True)
    try:
        stream = i.client.route(i)

        def check():
            if i.client.route(i) is not stream:
                raise Refused('You changed channels. Try again.')

        result = await stream.run(check, i.user.id, i.command.name, episode, restart)
    except Refused as error:
        result = str(error)
    except OFFLINE:
        result = 'VLC unavailable. Check the window, port and web interface, then retry.'
    await i.edit_original_response(content=discord.utils.escape_markdown(result))


@app.command(description='Play a file by episode code or filename suggestion')
@app.autocomplete(episode=choices)
async def play(i: discord.Interaction, episode: str, restart: bool=False):
    await execute(i, episode, restart)


@app.command(description='Request an episode after the current one')
@app.autocomplete(episode=choices)
async def queue(i: discord.Interaction, episode: str):
    await execute(i, episode)


@app.command(description='Play the next request or follow VLC shuffle')
async def skip(i: discord.Interaction):
    await execute(i)


@app.command(description='Go back in VLC')
async def previous(i: discord.Interaction):
    await execute(i)


@app.command(description='Pause or resume')
async def pause(i: discord.Interaction):
    await execute(i)


@app.command(description='Jump forward 90 seconds')
async def skipintro(i: discord.Interaction):
    await execute(i)


@app.command(description='Show the current file, progress and queue count')
async def nowplaying(i: discord.Interaction):
    await execute(i)


if __name__ == '__main__':
    root = Path(sys.executable if getattr(sys, 'frozen', False) else __file__).resolve().parent
    config = json.loads((root/'config.json').read_text(encoding='utf-8-sig'))
    if not config['password'] or not config['streams']:
        sys.exit('Set a VLC password and configure at least one stream.')
    client = Remote(config)
    if '--launch' in sys.argv:
        for row in config['streams']:
            subprocess.Popen([config['vlc'], '--no-one-instance', '--extraintf=http',
                              '--http-host=127.0.0.1', f"--http-port={row['port']}",
                              '--random', '--loop', *([row['playlist']] if row.get('playlist') else [])])
    client.run(os.getenv('DISCORD_TOKEN') or config['token'])

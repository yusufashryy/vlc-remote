import unittest
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
import discord
from bot import Remote, Refused


class Routing(unittest.TestCase):
    def test_channels(self):
        config = json.loads(Path('config.example.json').read_text())
        config['guild'] = 100
        for n, row in enumerate(config['streams'], 1):
            row['channel'] = n
        bot = Remote(config)
        self.assertEqual(len(bot.tree.get_commands(guild=bot.server)),7)
        user = Mock(spec=discord.Member)
        interaction = SimpleNamespace(user=user,guild_id=100)
        for n in range(1,6):
            user.voice.channel.id = n
            self.assertEqual(bot.route(interaction).port,8080+n)
        user.voice = None
        with self.assertRaises(Refused):
            bot.route(interaction)

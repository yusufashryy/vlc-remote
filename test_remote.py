import unittest
from unittest.mock import AsyncMock
from remote import Stream, Refused, playlist, resolve, suggest


def files(*names):
    return {'children':[{'id':str(n), 'type':'leaf', 'uri':'file:///C:/Media/'+name}
                        for n,name in enumerate(names, 1)]}


class Tests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.root = files('Show%20S01E03.mkv','Show.S01E04.mp4','Special.mkv')
        self.items = playlist(self.root, 8081)
        self.stream = Stream(8081, 'test')
        self.state = {'state':'playing','currentplid':1}
        self.stream.get = AsyncMock(side_effect=lambda endpoint='status', **kw:
                                    self.root if endpoint == 'playlist' else self.state)

    def test_codes(self):
        for q in ['Season 1 Episode 3','S01E03','s1e3','1x3']:
            self.assertEqual(resolve(self.items,q).id,'1')
            self.assertEqual(suggest(self.items,q)[0].id,'1')

    def test_limits(self):
        self.assertEqual(len(suggest(playlist(files(*['S01E01']*40),8081),'s1')),25)
        self.assertEqual(suggest(self.items,'special')[0].name,'Special.mkv')

    def test_duplicates(self):
        items = playlist(files('A.S01E03','B.S01E03'),8081)
        with self.assertRaises(Refused):
            resolve(items,'S01E03')
        self.assertEqual(resolve(items,items[1].key),items[1])

    def test_invalid(self):
        for q in ['http://example.com','C:/Media/S01E03.mkv','S01E99','']:
            with self.assertRaises(Refused):
                resolve(self.items,q)

    def test_stale(self):
        for items in [playlist(self.root,8082), playlist(files('Other.S01E03'),8081)]:
            with self.assertRaises(Refused):
                resolve(items,self.items[0].key)

    async def test_play(self):
        await self.stream.run(lambda:None,1,'play','1x4')
        self.stream.get.assert_awaited_with(command='pl_play',id='2')
        with self.assertRaises(Refused):
            await self.stream.run(lambda:None,2,'skip')

    async def test_queue(self):
        await self.stream.run(lambda:None,1,'queue','1x4')
        await self.stream.tick()
        self.assertEqual(len(self.stream.queue),1)
        self.state['currentplid']=3
        await self.stream.tick()
        self.stream.get.assert_awaited_with(command='pl_play',id='2')
        self.assertFalse(self.stream.queue)

    async def test_move(self):
        calls = iter([True,False])
        def check():
            if not next(calls):
                raise Refused()
        with self.assertRaises(Refused):
            await self.stream.run(check,1,'skip')
        self.assertEqual(self.stream.get.await_count,2)

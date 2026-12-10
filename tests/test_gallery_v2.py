"""Offline unit tests for Pixiv Art Gallery Windows v2.0 backend modules."""

import io
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from pixiv.gallery import BookmarkQuery, format_pixiv_novel_text
from pixiv.tag_search import (
    PixivSearchError,
    PixivSearchFailure,
    PixivSearchFailureKind,
    PixivTagMatch,
    PixivTagSearchEngine,
    PixivTagSource,
    PixivWallpaperSearchEnd,
    autocomplete_path,
    illustrations_path,
    is_pixiv_image_url,
    is_pixiv_media_url,
    parse_preview_pages,
)
from pixiv.wallpaper_library import AUTUMN, PINK, WallpaperLibrary, extract_accent_color


def _img_url(wid: int, page: int = 0, original: bool = False) -> str:
    folder = 'img-original' if original else 'img-master'
    return f'https://i.pximg.net/{folder}/img/2026/01/01/00/00/00/{wid}_p{page}.jpg'


def _work(wid: int, tags: list[str], width: int = 1440, height: int = 2600, illust_type: int = 0, restricted: int = 0, pages: int = 1) -> dict:
    return {
        'id': str(wid),
        'title': f'work-{wid}',
        'userName': 'artist',
        'userId': '42',
        'tags': tags,
        'width': width,
        'height': height,
        'pageCount': pages,
        'illustType': illust_type,
        'xRestrict': restricted,
        'url': _img_url(wid, 0),
    }


def _page(works: list[dict], total: int | None = None, translations: dict | None = None) -> dict:
    return {
        'error': False,
        'body': {
            'illust': {'data': works, 'total': len(works) if total is None else total},
            'tagTranslation': translations or {},
        },
    }


class GalleryV2Tests(unittest.TestCase):
    def test_tag_ranking_nfkc_and_fallback_translations(self):
        engine = PixivTagSearchEngine(
            autocomplete_fn=lambda q: {
                'candidates': [
                    {'tag_name': '夏の夜', 'tag_translation': None},
                    {'tag_name': '夜景', 'tag_translation': '夜间风景'},
                    {'tag_name': '夜', 'tag_translation': None},
                    {'tag_name': '星空', 'tag_translation': '夜空'},
                ]
            },
            illustrations_fn=lambda *_: _page([]),
        )
        items, failure = engine.suggest('夜')
        self.assertIsNone(failure)
        self.assertEqual([i.original_tag for i in items], ['夜', '夜景', '星空', '夏の夜'])
        self.assertTrue(all(i.source == PixivTagSource.AUTOCOMPLETE for i in items))

        # Half-width Katakana NFKC normalization
        nfkc_engine = PixivTagSearchEngine(
            autocomplete_fn=lambda _: {'candidates': [{'tag_name': 'ネオン街'}, {'tag_name': '青いネオン'}]},
            illustrations_fn=lambda *_: _page([]),
        )
        items2, _ = nfkc_engine.suggest(' ﾈｵﾝ ')
        self.assertEqual([i.original_tag for i in items2], ['ネオン街', '青いネオン'])

        # Fallback extraction when autocomplete endpoint is unavailable
        fb_engine = PixivTagSearchEngine(
            autocomplete_fn=lambda _: (_ for _ in ()).throw(
                PixivSearchError(PixivSearchFailure(PixivSearchFailureKind.UPSTREAM), endpoint_unavailable=True)
            ),
            illustrations_fn=lambda *_: _page(
                [_work(1, ['夜空', '冬の風景'])],
                translations={'冬の風景': {'zh': '冬季风景', 'en': 'Winter scenery', 'romaji': 'fuyu no fuukei'}},
            ),
        )
        for q in ('冬季', 'winter', 'fuyu'):
            res, err = fb_engine.suggest(q)
            self.assertIsNone(err)
            self.assertEqual(len(res), 1)
            self.assertEqual(res[0].original_tag, '冬の風景')
            self.assertEqual(res[0].display_name, '冬季风景')
            self.assertEqual(res[0].source, PixivTagSource.ILLUSTRATION_SEARCH)

    def test_tag_cache_and_multi_tag_portrait_ranking(self):
        calls = []
        clock = [0]

        def auto(word):
            calls.append(word)
            return {'candidates': [{'tag_name': f'夜{i}'} for i in range(15)]}

        engine = PixivTagSearchEngine(auto, lambda *_: _page([]), now_ms=lambda: clock[0])
        self.assertEqual(len(engine.suggest('夜', 10)[0]), 10)
        self.assertEqual(len(engine.suggest('夜', 3)[0]), 3)
        self.assertEqual(len(calls), 1)
        clock[0] = 90_001
        engine.suggest('夜')
        self.assertEqual(len(calls), 2)

        def search(word, match, page):
            if page == 1:
                return _page([_work(i, ['夜景']) for i in range(1, 17)] + [_work(30, ['夜景'], illust_type=2)], total=100)
            return _page(
                [_work(i, ['夜景'], width=1440 if i == 23 else 2000, height=3200 if i == 23 else 1000) for i in range(14, 24)]
                + [_work(31, ['夜景'], restricted=1)],
                total=100,
            )

        s_engine = PixivTagSearchEngine(lambda _: {}, search)
        result = s_engine.search_wallpapers(raw_query='夜')
        self.assertEqual(result.end, PixivWallpaperSearchEnd.FULL)
        self.assertEqual(len(result.items), 20)
        self.assertEqual(result.items[0].artwork.id, '23')
        ids = [c.artwork.id for c in result.items]
        self.assertNotIn('30', ids)
        self.assertNotIn('31', ids)

    def test_url_encoding_and_media_allowlist(self):
        path = illustrations_path('夜 雨 / A+B#', PixivTagMatch.EXACT, 2)
        self.assertIn('%E5%A4%9C%20%E9%9B%A8%20%2F%20A%2BB%23', path)
        self.assertIn('p=2&s_mode=s_tag_full', path)
        self.assertIn('keyword=%E5%A4%9C', autocomplete_path('夜'))

        self.assertTrue(is_pixiv_image_url(_img_url(97003966, 0)))
        self.assertFalse(is_pixiv_image_url('https://evil.example/img-master/img/2026/01/01/00/00/00/1_p0.jpg'))
        self.assertTrue(is_pixiv_media_url('https://i.pximg.net/user-profile/img/2026/01/01/12345.jpg'))

        pages = parse_preview_pages([
            {},
            {'urls': {'regular': _img_url(71, 1), 'original': _img_url(71, 1, original=True)}},
        ])
        self.assertEqual(len(pages), 1)
        self.assertEqual(pages[0]['index'], 1)

    def test_bookmark_query_and_novel_formatter(self):
        q = BookmarkQuery.parse('https://www.pixiv.net/users/12345/bookmarks/artworks/%E5%A4%9C%E6%99%AF?rest=hide')
        self.assertEqual((q.user_id, q.rest, q.tag), ('12345', 'hide', '夜景'))
        with self.assertRaises(ValueError):
            BookmarkQuery.parse('https://evil.example/users/12345/bookmarks/artworks')

        raw = '[chapter:第一章]\n[[rb:星空>ほしぞら]]の下で[newpage][[jumpuri:说明>https://pixiv.net]][uploadedimage:123]続き'
        formatted = format_pixiv_novel_text(raw)
        self.assertIn('【第一章】', formatted)
        self.assertIn('星空（ほしぞら）', formatted)
        self.assertIn('──────────', formatted)
        self.assertIn('[插图]', formatted)
        self.assertIn('続き', formatted)

    def test_wallpaper_library_lifecycle_and_accent(self):
        buf = io.BytesIO()
        Image.new('RGB', (64, 64), (210, 120, 80)).save(buf, format='PNG')
        png_bytes = buf.getvalue()
        accent = extract_accent_color(png_bytes)
        self.assertRegex(accent, r'^#[0-9a-f]{6}$')

        with tempfile.TemporaryDirectory() as tmp:
            lib = WallpaperLibrary(Path(tmp))
            lib.migrate_legacy('background.png')
            self.assertEqual(lib.current().key, AUTUMN.key)
            saved = lib.save(png_bytes, 'p-97003966-0', '夜空', artwork_id='97003966', artist='画师A', artist_id='1001')
            self.assertEqual(lib.current().key, saved.key)
            self.assertEqual(saved.resolved_artwork_id, '97003966')
            self.assertTrue(lib.file_for(saved.key).is_file())
            self.assertTrue(lib.remove(saved.key))
            self.assertFalse(lib.file_for(saved.key).exists())
            lib.select(PINK.key)
            self.assertEqual(lib.current().key, PINK.key)
            lib.clear()
            self.assertEqual(lib.history(), [])


if __name__ == '__main__':
    unittest.main()

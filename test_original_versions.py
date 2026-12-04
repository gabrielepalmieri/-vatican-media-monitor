import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch
import original_versions as versions
from vaticanist_authors import match_bylines


class OriginalVersionsTests(unittest.TestCase):
    original = 'https://publisher.example/report-original'
    translated = 'https://publisher.example/traduction'

    def page(self, url, author='Christopher Lamb', original=None, language='fr'):
        article = {'@type':'NewsArticle','url':url,'headline':'Pope Vatican report',
                   'datePublished':'2026-12-03T12:00:00+01:00','inLanguage':language}
        if original: article['translationOfWork'] = {'url':original}
        return (f'<html lang="{language}"><meta name="author" content="{author}">'
                f'<link rel="canonical" href="{url}"><script type="application/ld+json">'
                + json.dumps(article) + '</script>')

    def test_publisher_declared_original_is_not_assumed_english(self):
        metadata = versions.page_versions(self.page(self.translated, original=self.original), self.translated)
        self.assertEqual(metadata['original'], self.original)
        self.assertEqual(metadata['language'], 'Français')
        self.assertIsNone(versions.page_versions(self.page(self.original, language='en'),self.original)['original'])

    def test_unrelated_article_does_not_supply_original(self):
        page = self.page(self.translated) + '<script type="application/ld+json">' + json.dumps({
            '@type':'NewsArticle','url':'https://publisher.example/unrelated',
            'translationOfWork':{'url':self.original}}) + '</script>'
        self.assertIsNone(versions.page_versions(page,self.translated)['original'])

    def test_recovery_preserves_translation_and_real_publication_time(self):
        person = match_bylines(['Christopher Lamb'])[0]
        parent = {'url':self.translated,'published':'2026-12-03T15:00:00+00:00',
                  'kind':'news','vaticanist_ids':[person['id']]}
        for author, expected in [('Christopher Lamb',2),('Another Reporter',1)]:
            items = [dict(parent)]
            def fetch(url):
                return self.page(url, author=author, original=self.original if url==self.translated else None),url
            with tempfile.TemporaryDirectory() as directory, patch.object(versions,'CACHE',Path(directory)/'cache.json'), patch.object(versions,'fetch_article',fetch):
                versions.recover_original_versions(items,lambda title:'Vaticano',lambda title:True,
                    now=datetime(2026,12,4,tzinfo=timezone.utc))
                self.assertEqual(len(items),expected)
                self.assertEqual(items[0]['url'],self.translated)
                if expected==2:
                    self.assertEqual(items[1]['url'],self.original)
                    self.assertEqual(items[1]['published'],'2026-12-03T11:00:00+00:00')
                    self.assertEqual(sorted(items,key=lambda x:x['published'],reverse=True)[0]['url'],self.translated)


if __name__=='__main__': unittest.main()

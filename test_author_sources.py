from datetime import datetime, timezone
import unittest
from author_sources import cnn_url, parse_cnn_article
from fetch_news import topic_for, valid_title


class CNNAuthorTests(unittest.TestCase):
    url = 'https://www.cnn.com/2026/12/03/europe/report'
    now = datetime(2026,12,4,10,tzinfo=timezone.utc)

    def page(self, author='Christopher Lamb', stamp='2026-12-03T11:11:23Z', canonical=None):
        return f'''<meta name="author" content="{author}"><meta property="og:title" content="Vatican anti-abuse report | CNN"><meta property="article:published_time" content="{stamp}"><link rel="canonical" href="{canonical or self.url}">'''

    def parse(self, page):
        return parse_cnn_article(page,self.url,'Christopher Lamb','https://www.cnn.com/profiles/christopher-lamb',topic_for,valid_title,now=self.now)

    def test_confirmed_original_metadata(self):
        item=self.parse(self.page())
        self.assertEqual(item['author'],'Christopher Lamb')
        self.assertEqual(item['source'],'CNN')
        self.assertEqual(item['language'],'English')
        self.assertEqual(item['topic'],'Abusi e tutela')
        self.assertTrue(item['author_verified'])
        self.assertEqual(item['url'],self.url)

    def test_profile_does_not_attribute_another_author(self):
        self.assertIsNone(self.parse(self.page(author='Another Reporter')+'<p>Christopher Lamb</p>'))
        self.assertIsNone(self.parse('<p>By Christopher Lamb, CNN</p>'))

    def test_stale_future_and_different_canonical_are_rejected(self):
        self.assertIsNone(self.parse(self.page(stamp='2026-11-01T10:00:00Z')))
        self.assertIsNone(self.parse(self.page(stamp='2026-12-05T10:00:00Z')))
        self.assertIsNone(self.parse(self.page(canonical='https://www.cnn.com/2026/12/03/europe/another-report')))

    def test_regional_host_normalization_and_scope(self):
        self.assertEqual(cnn_url('https://edition.cnn.com/2026/12/03/europe/report?utm_source=share'),self.url)
        self.assertIsNone(cnn_url('https://cnnespanol.cnn.com/2026/12/03/mundo/report'))
        self.assertIsNone(cnn_url('https://fakecnn.com/2026/12/03/europe/report'))

    def test_west_bank_is_not_finance(self):
        self.assertEqual(topic_for('Pope Leo condemns attacks on Palestinian churches in West Bank'),'Pace e diplomazia')
        self.assertEqual(topic_for('World Bank announces new financing'),'Finanze')
        self.assertEqual(topic_for('Catholic Church abuse in the West Bank'),'Abusi e tutela')


if __name__=='__main__': unittest.main()

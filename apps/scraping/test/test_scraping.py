from rest_framework.test import APITestCase

from apps.scraping.services.runner import run_scraper



class TestScraping(APITestCase):
    async def test_scraping(self):
        await run_scraper(1, 1, "biking_point")
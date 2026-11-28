from asgiref.sync import sync_to_async
from rest_framework.test import APITestCase

from apps.catalog.models import Bicycle
from apps.scraping.services.runner import run_scraper


class TestScraping(APITestCase):
    async def test_scraping(self):
        await run_scraper(1, 1, "biking_point")

        bicycles = await sync_to_async(lambda: Bicycle.objects.all())()

        self.assertTrue(await bicycles.aexists())

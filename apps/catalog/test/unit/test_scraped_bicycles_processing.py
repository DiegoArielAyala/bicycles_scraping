from dataclasses import asdict
from django.utils.timezone import localdate
import pytest

from bs4 import BeautifulSoup
from unittest.mock import ANY, MagicMock, call, patch

from apps.catalog.services.bicycles import create_new_bicycles, process_scraped_bicycles, process_scraped_prices, update_existing_bicycles
from apps.scraping.dtos import ScrapedBycicles, ScrapedPrices
from core.exceptions import InvalidFormError


@pytest.fixture
def scraped_price_factory():
    def create_scraped_price(reference, current_price, img="https://example.com/image.jpg"):
        product_element = BeautifulSoup(
            "<div>Test Product</div>",
            "html.parser"
        ).div

        return ScrapedPrices(reference, current_price, product_element)

    return create_scraped_price

@pytest.fixture
def scraped_bicycle_factory():
    def create_new_bicycle(reference, current_price, name, url):
        web = "test_web"
        last_seen_at = localdate()
        return ScrapedBycicles(reference, current_price, name, web, url, last_seen_at)
    return create_new_bicycle


@pytest.fixture
def price_history_updates_factory():
    def create_updates(reference, current_price, bicycle_id):
        return {
            "reference": reference,
            "current_price": current_price,
            "bicycle_id": bicycle_id,
        }
    return create_updates


@pytest.fixture
def current_prices_by_id_factory():
    def create_dict(bicycle_id, current_price):
        return {bicycle_id: current_price}
    return create_dict


@patch("apps.catalog.services.bicycles.get_bicycles_data_from_db")
def test_process_scraped_prices_with_new_bicycles(mock_get_bicycles_data_from_db, scraped_price_factory):
    scraped_prices = [
        scraped_price_factory("11111", 1000), 
        scraped_price_factory("22222", 2000),
    ]

    mock_get_bicycles_data_from_db.return_value = [{}, {}]

    new_scraped_prices, price_history_updates, current_prices_by_id, img_url_checks = process_scraped_prices(scraped_prices, "test_web")

    assert new_scraped_prices == scraped_prices
    assert price_history_updates == []
    assert current_prices_by_id == {}
    assert img_url_checks == []
    
    mock_get_bicycles_data_from_db.assert_called_once_with("test_web")


@patch("apps.catalog.services.bicycles.get_bicycles_data_from_db")
def test_process_scraped_prices_with_mixed_bicycles(mock_get_bicycles_data_from_db, scraped_price_factory):
    new_bicycle = scraped_price_factory("11111", 1000)
    existing_bicycle = scraped_price_factory("22222", 2000)

    scraped_prices = [new_bicycle, existing_bicycle]

    mock_get_bicycles_data_from_db.return_value = (
        {
            "22222": {"bicycle_id": 1, "current_price": 2000},
        },
        {
            1: 2000,
        }
    )

    new_scraped_prices, price_history_updates, current_prices_by_id, img_url_checks = process_scraped_prices(scraped_prices, "test_web")

    assert new_scraped_prices == [new_bicycle]
    assert price_history_updates == [
        {
            "reference": "22222",
            "current_price": 2000,
            "bicycle_id": 1,
        }
    ]
    assert current_prices_by_id == {1: 2000}
    assert img_url_checks == [
        {
            "reference": "22222",
            "img": existing_bicycle.img,
        }
    ]

    mock_get_bicycles_data_from_db.assert_called_once_with("test_web")


@patch("apps.catalog.services.bicycles.get_bicycles_data_from_db")
def test_process_scraped_prices_with_existing_bicycles(mock_get_bicycles_data_from_db, scraped_price_factory):
    scraped_prices = [
        scraped_price_factory("11111", 1000), 
        scraped_price_factory("22222", 2000),
    ]

    bicycles_by_reference = {
        "11111": {"bicycle_id": 1, "current_price": 1000},
        "22222": {"bicycle_id": 2, "current_price": 2000},
    }
    
    current_prices = {
        1: 1000,
        2: 2000,
    }

    mock_get_bicycles_data_from_db.return_value = (bicycles_by_reference, current_prices)

    new_scraped_prices, price_history_updates, current_prices_by_id, img_url_checks = process_scraped_prices(scraped_prices, "test_web")

    assert new_scraped_prices == []
    assert price_history_updates == [
        {
            "reference": "11111",
            "current_price": 1000,
            "bicycle_id": 1,
        },
        {
            "reference": "22222",
            "current_price": 2000,
            "bicycle_id": 2,
        },
    ]
    assert current_prices_by_id == current_prices
    assert img_url_checks == [
        {
            "reference": "11111",
            "img": scraped_prices[0].img,
        },
        {
            "reference": "22222",
            "img": scraped_prices[1].img,
        },
    ]

    mock_get_bicycles_data_from_db.assert_called_once_with("test_web")

@patch("apps.catalog.services.bicycles.get_bicycles_data_from_db")
def test_process_scraped_prices_with_empty_list(mock_get_bicycles_data_from_db):
    mock_get_bicycles_data_from_db.return_value = [{}, {}]

    result = process_scraped_prices([], "test_web")

    assert result == ([], [], {}, [])

    mock_get_bicycles_data_from_db.assert_called_once_with("test_web")

@patch("apps.catalog.services.bicycles.create_new_bicycles")
@patch("apps.catalog.services.bicycles.update_existing_bicycles")
@patch("apps.catalog.services.bicycles.check_img_urls")
def test_process_scraped_bicycles_with_just_new_bicycles(mock_check_img_urls, mock_update_existing_bicycles, mock_create_new_bicycles, scraped_price_factory):
    new_bicycles = [scraped_price_factory("11111", 1000)]
    
    process_scraped_bicycles(new_bicycles, {}, {}, {})

    mock_create_new_bicycles.assert_called_once_with(new_bicycles)
    mock_update_existing_bicycles.assert_not_called()
    mock_check_img_urls.assert_not_called()

@patch("apps.catalog.services.bicycles.create_new_bicycles")
@patch("apps.catalog.services.bicycles.update_existing_bicycles")
@patch("apps.catalog.services.bicycles.check_img_urls")
def test_process_scraped_bicycles_with_just_price_history_updates(mock_check_img_urls, mock_update_existing_bicycles, mock_create_new_bicycles):
    price_history_updates = {
        "reference": "11111",
        "current_price": 1000,
        "bicycle_id":1,
    }

    current_prices_by_id = {
        1: 1000
    }

    img_url_checks = {
        1: "https://example.com/image.jpg"
    }

    process_scraped_bicycles([], price_history_updates, current_prices_by_id, img_url_checks)

    mock_create_new_bicycles.assert_not_called()
    mock_update_existing_bicycles.assert_called_once_with(price_history_updates, current_prices_by_id)
    mock_check_img_urls.assert_called_once_with(img_url_checks)


@patch("apps.catalog.services.bicycles.create_new_bicycles")
@patch("apps.catalog.services.bicycles.update_existing_bicycles")
@patch("apps.catalog.services.bicycles.check_img_urls")
def test_process_scraped_bicycles_with_mixed_bicycles(mock_check_img_urls, mock_update_existing_bicycles, mock_create_new_bicycles, scraped_price_factory):
    new_bicycles = [scraped_price_factory("11111", 1000)]

    price_history_updates = {
        "reference": "11111",
        "current_price": 1000,
        "bicycle_id":1,
    }

    current_prices_by_id = {
        1: 1000
    }

    img_url_checks = {
        1: "https://example.com/image.jpg"
    }

    process_scraped_bicycles(new_bicycles, price_history_updates, current_prices_by_id, img_url_checks)

    mock_create_new_bicycles.assert_called_once_with(new_bicycles)
    mock_update_existing_bicycles.assert_called_once_with(price_history_updates, current_prices_by_id)
    mock_check_img_urls.assert_called_once_with(img_url_checks)



@patch("apps.catalog.services.bicycles.create_new_bicycles")
@patch("apps.catalog.services.bicycles.update_existing_bicycles")
@patch("apps.catalog.services.bicycles.check_img_urls")
def test_process_scraped_bicycles_with_empty_lists(mock_check_img_urls, mock_update_existing_bicycles, mock_create_new_bicycles):
    process_scraped_bicycles([], {}, {}, {})

    mock_create_new_bicycles.assert_not_called()
    mock_update_existing_bicycles.assert_not_called()
    mock_check_img_urls.assert_not_called()


@patch("apps.catalog.services.bicycles.save_new_bicycles")
@patch("apps.catalog.services.bicycles.validated_bicycle_form")
def test_create_new_bicycles_with_valid_forms(mock_validated_bicycle_form, mock_save_new_bicycles, scraped_bicycle_factory):
    mock_form = MagicMock()
    mock_bicycle = MagicMock()
    mock_form.save.return_value = mock_bicycle
    mock_validated_bicycle_form.return_value = mock_form

    new_bicycles = [scraped_bicycle_factory("11111", 1000, "test_bicycle", "https://www.example.com/bicycle/1")]
    
    create_new_bicycles(new_bicycles)

    mock_validated_bicycle_form.assert_called_once_with(asdict(new_bicycles[0]))
    mock_form.save.assert_called_once_with(commit=False)
    mock_save_new_bicycles.assert_called_once_with([mock_bicycle])


@patch("apps.catalog.services.bicycles.save_new_bicycles")
@patch("apps.catalog.services.bicycles.validated_bicycle_form")
def test_create_new_bicycles_with_invalid_forms(mock_validated_bicycle_form, mock_save_new_bicycles, scraped_bicycle_factory):    
    mock_validated_bicycle_form.side_effect = InvalidFormError
    
    new_bicycles = [scraped_bicycle_factory(11111, -1, "test_bicycle", "https://www.example.com/bicycle/1")]

    create_new_bicycles(new_bicycles)

    mock_validated_bicycle_form.assert_called_once_with(asdict(new_bicycles[0]))
    mock_save_new_bicycles.assert_not_called()

@patch("apps.catalog.services.bicycles.save_new_bicycles")
@patch("apps.catalog.services.bicycles.validated_bicycle_form")
def test_create_new_bicycles_with_mixed_forms(mock_validated_bicycle_form, mock_save_new_bicycles, scraped_bicycle_factory):
    mock_form = MagicMock()
    mock_bicycle = MagicMock()
    mock_form.save.return_value = mock_bicycle
    
    mock_validated_bicycle_form.side_effect = [mock_form, InvalidFormError] 

    new_bicycles = [
        scraped_bicycle_factory("11111", 1000, "test_bicycle", "https://www.example.com/bicycle/1"), 
        scraped_bicycle_factory(22222, -2, "test_bicycle", "https://www.example.com/bicycle/2"),
    ]

    create_new_bicycles(new_bicycles)

    assert mock_validated_bicycle_form.call_count == 2
    mock_form.save.assert_called_once_with(commit=False)
    mock_save_new_bicycles.assert_called_once_with([mock_bicycle])


@patch("apps.catalog.services.bicycles.save_new_bicycles")
@patch("apps.catalog.services.bicycles.validated_bicycle_form")
def test_create_new_bicycles_with_empty_list(mock_validated_bicycle_form, mock_save_new_bicycles):
    create_new_bicycles([])

    mock_validated_bicycle_form.assert_not_called()
    mock_save_new_bicycles.assert_not_called()


@patch("apps.catalog.services.bicycles.save_prices")
@patch("apps.catalog.services.bicycles.update_last_seen_at")
@patch("apps.catalog.services.bicycles.send_price_drop_emails")
@patch("apps.catalog.services.bicycles.transaction.atomic")
def test_update_existing_bicycles_without_price_drops(mock_atomic, mock_send_price_drop_emails, mock_update_last_seen_at, mock_save_prices, price_history_updates_factory, current_prices_by_id_factory):
    price_history_updates = [price_history_updates_factory("11111", 1000, 1)]
    current_prices_by_id = current_prices_by_id_factory(1, 1000)
    
    update_existing_bicycles(price_history_updates, current_prices_by_id)

    mock_save_prices.assert_called_once()
    mock_update_last_seen_at.assert_called_once()
    mock_send_price_drop_emails.assert_not_called()


@patch("apps.catalog.services.bicycles.send_price_drop_emails")
@patch("apps.catalog.services.bicycles.update_last_seen_at")
@patch("apps.catalog.services.bicycles.save_prices")
@patch("apps.catalog.services.bicycles.transaction.atomic")
def test_update_existing_bicycles_with_price_drops(mock_atomic, mock_save_prices, mock_update_last_seen_at, mock_send_price_drop_emails, price_history_updates_factory, current_prices_by_id_factory):
    price_history_updates = [price_history_updates_factory("11111", 500, 1)]
    current_prices_by_id = current_prices_by_id_factory(1, 1000)

    update_existing_bicycles(price_history_updates, current_prices_by_id)

    mock_save_prices.assert_called_once()
    mock_update_last_seen_at.assert_called_once()
    mock_send_price_drop_emails.assert_called_once()


@patch("apps.catalog.services.bicycles.send_price_drop_emails")
@patch("apps.catalog.services.bicycles.update_last_seen_at")
@patch("apps.catalog.services.bicycles.save_prices")
@patch("apps.catalog.services.bicycles.transaction.atomic")
def test_update_existing_bicycles_with_empty_update_list(mock_atomic, mock_save_prices, mock_update_last_seen_at, mock_send_price_drop_emails, current_prices_by_id_factory):    
    current_prices_by_id = current_prices_by_id_factory(1, 1000)
    
    update_existing_bicycles([], current_prices_by_id)

    mock_save_prices.assert_called_once_with([], [])
    mock_update_last_seen_at.assert_called_once_with([])
    mock_send_price_drop_emails.assert_not_called()


@patch("apps.catalog.services.bicycles.send_price_drop_emails")
@patch("apps.catalog.services.bicycles.update_last_seen_at")
@patch("apps.catalog.services.bicycles.save_prices")
@patch("apps.catalog.services.bicycles.transaction.atomic")
def test_update_existing_bicycles_execution_order(mock_atomic, mock_save_prices, mock_update_last_seen_at, mock_send_price_drop_emails, price_history_updates_factory, current_prices_by_id_factory):
    price_history_updates = [price_history_updates_factory("11111", 500, 1)]
    current_prices_by_id = current_prices_by_id_factory(1, 1000)
    manager = MagicMock()

    manager.attach_mock(mock_atomic, "atomic")
    manager.attach_mock(mock_save_prices, "save_prices")
    manager.attach_mock(mock_update_last_seen_at, "update_last_seen")
    manager.attach_mock(mock_send_price_drop_emails, "send_emails")

    update_existing_bicycles(price_history_updates, current_prices_by_id)

    assert manager.mock_calls == [
        call.atomic(),
        call.atomic().__enter__(),
        call.save_prices(ANY, ANY),
        call.update_last_seen(ANY),
        call.atomic().__exit__(None, None, None),
        call.send_emails(ANY),
    ]
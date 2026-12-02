import logging

from dataclasses import asdict
from datetime import timedelta
from django.db import transaction
from django.utils import timezone

from apps.alerts.services.price_alerts import send_price_drop_emails
from apps.catalog.forms import validated_bicycle_form
from apps.catalog.services.price_history import prepare_price_history_objects, prepare_current_price_updates, save_prices
from apps.scraping.dtos import ScrapedBycicles
from apps.catalog.models import Bicycle, PriceHistory
from core.exceptions import InvalidFormError
from core.logging import log_function, log_context

logger = logging.getLogger(__name__)


def process_scraped_prices(scraped_prices, web):
    bicycles_by_reference, current_prices_by_id = get_bicycles_data_from_db(web)
    new_scraped_prices = []
    price_history_updates = []
    img_url_checks = []

    for scraped_price in scraped_prices:
        if scraped_price.reference not in bicycles_by_reference:
            new_scraped_prices.append(scraped_price)
        else:
            price_history_updates.append({
                "reference":scraped_price.reference,
                "current_price":scraped_price.current_price,
                "bicycle_id":bicycles_by_reference[scraped_price.reference]["bicycle_id"],
                })
            img_url_checks.append({
                "reference": scraped_price.reference,
                "img": scraped_price.img,
            })
    
    return new_scraped_prices, price_history_updates, current_prices_by_id, img_url_checks

@log_function
def process_scraped_bicycles(new_bicycles: list[ScrapedBycicles], price_history_updates, current_prices_by_id, img_url_checks):
    logger.debug(
        "Process scraped bicycles",
        extra={
            "event": "process_scraped_bicycles",
            "new_bicycles": len(new_bicycles),
            "price_history_updates": len(price_history_updates),
        },
    )

    if new_bicycles:
        create_new_bicycles(new_bicycles)

    if price_history_updates:
        update_existing_bicycles(price_history_updates, current_prices_by_id)
    
    if img_url_checks:
        check_img_urls(img_url_checks)


def update_existing_bicycles(price_history_updates, current_prices_by_id):
    price_history_objects = prepare_price_history_objects(price_history_updates)

    bicycles_objects, price_drops = prepare_current_price_updates(price_history_objects, current_prices_by_id)

    with transaction.atomic():
        save_prices(price_history_objects, bicycles_objects)
        update_last_seen_at(price_history_objects)

    if price_drops:
        send_price_drop_emails(price_drops)


def check_img_urls(img_url_checks):
    img_url_by_reference = {}
    for check in img_url_checks:
        img_url_by_reference[check["reference"]] = check["img"]
    
    references_to_check = [check["reference"] for check in img_url_checks]
    bicycles = Bicycle.objects.filter(reference__in=references_to_check)
    
    bicycles_to_update = []

    for bicycle in bicycles:
        if bicycle.img != img_url_by_reference[bicycle.reference]:
            bicycle.img = img_url_by_reference[bicycle.reference]
            bicycles_to_update.append(bicycle)

    if bicycles_to_update:
        update_bicycles_img(bicycles_to_update)

def update_bicycles_img(bicycles_to_update):
    Bicycle.objects.bulk_update(bicycles_to_update, ["img"])

    logger.info("Update bicycles images", extra={
        "event": "update_bicycles_images",
        "count": len(bicycles_to_update),
    })

def create_new_bicycles(new_bicycles):
    with log_context("create_new_bicycles", logger=logger):
        validated_bicycle_forms = []
        
        for new_bicycle in new_bicycles:
            new_bicycle_dict = asdict(new_bicycle)
            try:
                bicycle_form = validated_bicycle_form(new_bicycle_dict)
                validated_bicycle_forms.append(bicycle_form.save(commit=False))
            except InvalidFormError as e:
                logger.warning(
                    "Invalid form",
                    extra={
                        "event": "invalid_form",
                        "reference": new_bicycle_dict["reference"],
                        "error": str(e),
                    },
                )
                continue
        if validated_bicycle_forms:
            save_new_bicycles(validated_bicycle_forms)


def save_new_bicycles(validated_bicycle_forms):
    logger.info(
        "Saving new bicycles",
        extra={
            "event": "saving_new_bicycles",
            "number_of_new_bicycles": len(validated_bicycle_forms),
        },
    )
    with transaction.atomic():
        new_bicycles = Bicycle.objects.bulk_create(validated_bicycle_forms)
        new_price_histories = []
        today = timezone.localdate()

        for new_bicycle in new_bicycles:
            new_price_histories.append(PriceHistory(bicycle_id=new_bicycle.id, date=today, price=new_bicycle.current_price))
            
        PriceHistory.objects.bulk_create(new_price_histories, update_conflicts=True, update_fields=["price"], unique_fields=["bicycle", "date"]) 

def get_bicycles_data_from_db(web):
    bicycles = list(Bicycle.objects.filter(web=web).values_list("reference", "id", "current_price"))

    bicycles_by_reference = {}
    current_prices_by_id = {}

    for reference, bicycle_id, current_price in bicycles:
        bicycles_by_reference[reference] = {
            "bicycle_id": bicycle_id,
            "current_price": current_price,
        }
        current_prices_by_id[bicycle_id] = current_price

    return bicycles_by_reference, current_prices_by_id

def delete_bicycles(web):
    logger.debug(
        "Start inactive bicycles",
        extra={
            "event": "start_inactive_bicycles",
        },
    )

    cutoff = timezone.localdate() - timedelta(days=2)
    inactive_bicycles = Bicycle.objects.filter(web=web, is_active=True, last_seen_at__lt=cutoff).update(is_active=False)
      
    logger.info(
        "Inactive bicycles",
        extra={
            "event": "inactive_bicycles",
            "count": inactive_bicycles,
        },
    )


def update_last_seen_at(price_history_objects):
    bicycles_ids = [update.bicycle_id for update in price_history_objects]
    
    bicycles = Bicycle.objects.filter(id__in=bicycles_ids).update(last_seen_at=timezone.localdate(), is_active=True)

    logger.info(
        "Update last seen at",
        extra={
            "event": "update_last_seen_at",
            "count": bicycles,
        },
    )

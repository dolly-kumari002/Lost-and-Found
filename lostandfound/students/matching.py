import re
from functools import lru_cache

from django.db.models import Q
from PIL import Image, ImageOps

from .models import Item, MatchSuggestion
from .private_storage import private_upload_storage


MINIMUM_MATCH_SCORE = 40
COMMON_WORDS = {"a", "an", "and", "for", "in", "is", "it", "my", "of", "on", "the", "to", "with"}


def _words(item):
    text = f"{item.title} {item.description}".lower()
    return set(re.findall(r"[^\W_]+", text, flags=re.UNICODE)) - COMMON_WORDS


@lru_cache(maxsize=2048)
def _photo_hash(image_name):
    """Make a small grayscale hash so similar photos can be compared quickly."""
    try:
        with private_upload_storage.open(image_name, "rb") as photo_file:
            with Image.open(photo_file) as original:
                image = ImageOps.exif_transpose(original).convert("L").resize((8, 8), Image.Resampling.LANCZOS)
                pixels = list(image.getdata())
    except (OSError, ValueError):
        return None

    average = sum(pixels) / len(pixels)
    return sum(1 << index for index, pixel in enumerate(pixels) if pixel >= average)


def get_photo_similarity(lost_item, found_item):
    if not lost_item.image or not found_item.image:
        return 0
    lost_hash = _photo_hash(lost_item.image.name)
    found_hash = _photo_hash(found_item.image.name)
    if lost_hash is None or found_hash is None:
        return 0
    matching_bits = 64 - (lost_hash ^ found_hash).bit_count()
    return matching_bits / 64


def get_match_score(lost_item, found_item):
    """Score a possible pair from 0 to 100 using details both reporters entered."""
    lost_words = _words(lost_item)
    found_words = _words(found_item)
    shared_words = lost_words & found_words
    same_category = lost_item.category_id == found_item.category_id
    same_location = lost_item.location_id == found_item.location_id
    same_area = (
        lost_item.location.parent_id is not None
        and lost_item.location.parent_id == found_item.location.parent_id
    )
    days_apart = abs((lost_item.date_lost_found - found_item.date_lost_found).days)
    photo_similarity = get_photo_similarity(lost_item, found_item)

    # Avoid suggesting an item based only on a broad category or a close date.
    close_photo_match = same_category and photo_similarity >= 0.85 and days_apart <= 30
    if not shared_words and not (
        (same_category and (same_location or same_area) and days_apart <= 3)
        or close_photo_match
    ):
        return 0

    score = 0
    if same_category:
        score += 25
    if lost_words and found_words:
        score += round(40 * len(shared_words) / len(lost_words | found_words))
    if same_location:
        score += 15
    elif same_area:
        score += 8
    score += 10 - min(days_apart, 10)
    if photo_similarity >= 0.75:
        score += round(min(10, (photo_similarity - 0.75) * 40))
    return score


def get_match_reasons(lost_item, found_item):
    """Return broad reasons without revealing words from a private found report."""
    reasons = []
    if lost_item.category_id == found_item.category_id:
        reasons.append("Same category")
    if lost_item.location_id == found_item.location_id:
        reasons.append("Same campus location")
    elif lost_item.location.parent_id and lost_item.location.parent_id == found_item.location.parent_id:
        reasons.append("Same campus area")
    if _words(lost_item) & _words(found_item):
        reasons.append("Descriptions are similar")
    if get_photo_similarity(lost_item, found_item) >= 0.85:
        reasons.append("Photos look similar")
    days_apart = abs((lost_item.date_lost_found - found_item.date_lost_found).days)
    if days_apart <= 3:
        reasons.append("Reported within a few days")
    return ", ".join(reasons)


def refresh_matches_for_item(item):
    """Replace this item's saved suggestions with current open opposite-type reports."""
    MatchSuggestion.objects.filter(Q(lost_item=item) | Q(found_item=item)).delete()

    if item.status != "open":
        return

    if item.type == "lost":
        lost_item = item
        other_items = Item.objects.filter(type="found", status="open").select_related("location").exclude(pk=item.pk)
    elif item.type == "found":
        found_item = item
        other_items = Item.objects.filter(type="lost", status="open").select_related("location").exclude(pk=item.pk)
    else:
        return

    for other_item in other_items:
        if item.type == "lost":
            found_item = other_item
        else:
            lost_item = other_item

        score = get_match_score(lost_item, found_item)
        if score >= MINIMUM_MATCH_SCORE:
            MatchSuggestion.objects.create(
                lost_item=lost_item,
                found_item=found_item,
                score=score,
            )

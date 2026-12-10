from django.core.management.base import BaseCommand
from django.db import transaction

from students.matching import MINIMUM_MATCH_SCORE, get_match_score
from students.models import Item, MatchSuggestion


class Command(BaseCommand):
    help = "Rebuild saved match suggestions for all open lost and found reports."

    def handle(self, *args, **options):
        with transaction.atomic():
            MatchSuggestion.objects.all().delete()
            lost_items = Item.objects.filter(type="lost", status="open").select_related("location")
            found_items = Item.objects.filter(type="found", status="open").select_related("location")
            suggestions = []

            for lost_item in lost_items:
                for found_item in found_items:
                    score = get_match_score(lost_item, found_item)
                    if score >= MINIMUM_MATCH_SCORE:
                        suggestions.append(MatchSuggestion(
                            lost_item=lost_item,
                            found_item=found_item,
                            score=score,
                        ))

            MatchSuggestion.objects.bulk_create(suggestions)
        self.stdout.write(self.style.SUCCESS(f"Saved {len(suggestions)} match suggestion(s)."))

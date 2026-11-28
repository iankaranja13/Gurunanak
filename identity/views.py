"""identity views are split by owner to avoid merge conflicts. Add your views to your own module."""

from identity.views_accuracy import accuracy  # Rich
from identity.views_register import register, register_matches, register_use_existing  # Ian
from identity.views_review import review_decide, review_detail, review_queue, review_reverse  # Delton

__all__ = [
    "register",
    "register_matches",
    "register_use_existing",
    "review_queue",
    "review_detail",
    "review_decide",
    "review_reverse",
    "accuracy",
]

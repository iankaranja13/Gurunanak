"""identity views are split by owner to avoid merge conflicts. Add your views to your own module."""

from identity.views_accuracy import accuracy  # Rich
from identity.views_register import register, register_check  # Ian
from identity.views_review import review_queue  # Delton

__all__ = ["register", "register_check", "review_queue", "accuracy"]

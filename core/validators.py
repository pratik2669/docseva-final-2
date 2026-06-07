import re

from django.core.exceptions import ValidationError
from django.utils.translation import gettext as _


class NumberAndSpecialCharacterValidator:
    def validate(self, password, user=None):
        errors = []
        if not re.search(r"\d", password or ""):
            errors.append(_("Password must contain at least one number."))
        if not re.search(r"[^A-Za-z0-9]", password or ""):
            errors.append(_("Password must contain at least one special character."))
        if errors:
            raise ValidationError(errors)

    def get_help_text(self):
        return _("Your password must contain at least one number and one special character.")

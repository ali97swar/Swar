# -*- coding: utf-8 -*-
import re

from odoo import http
from odoo.http import request
from odoo.addons.phone_validation.tools import phone_validation
from odoo.exceptions import UserError


class PhoneValidationController(http.Controller):

    @http.route("/online_appointment/phone/validate", type="json", auth="public", csrf=False)
    def validate_phone(self, number, country_code=None):
        env = request.env

        number = (number or "").strip()

        if not number:
            return {
                "valid": False,
                "message": "Empty phone number.",
                "formatted": False,
            }

        if not country_code:
            company = env.company
            country_code = company.country_id.code or False

        # ---- Our strict BH rules ----
        digits = re.sub(r"\D", "", number or "")

        if not digits:
            return {
                "valid": False,
                "message": "Empty phone number.",
                "formatted": False,
            }

        if digits.startswith("973"):
            local = digits[3:]
        else:
            local = digits

        # Must be exactly 8 local digits
        if len(local) != 8:
            return {
                "valid": False,
                "message": "Please enter a Bahrain number with 8 digits (optionally with +973).",
                "formatted": False,
            }

        # Must start with 3 (mobile)
        if not local.startswith("3"):
            return {
                "valid": False,
                "message": "Please enter a valid Bahrain mobile number starting with 3.",
                "formatted": False,
            }

        # ---- Delegate to Odoo phone_validation ----
        try:
            Country = env["res.country"]
            country_rec = Country.search([("code", "=", country_code)], limit=1)
            country_phone_code = country_rec.phone_code or env.company.country_id.phone_code or 0

            formatted = phone_validation.phone_format(
                number,
                country_code,
                country_phone_code,
                "INTERNATIONAL",
                True,
            )
        except UserError as e:
            return {
                "valid": False,
                "message": e.name or "Invalid phone number.",
                "formatted": False,
            }

        return {
            "valid": True,
            "message": "",
            "formatted": formatted or False,
        }

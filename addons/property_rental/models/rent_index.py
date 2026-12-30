from odoo import api, fields, models
from odoo.exceptions import ValidationError

UNIT_TYPES = [
    ("studio", "Studio"),
    ("1br", "1 Bedroom"),
    ("2br", "2 Bedrooms"),
    ("3br", "3 Bedrooms"),
    ("office", "Office"),
    ("shop", "Shop"),
]


class PropertyRentIndex(models.Model):
    """One central price list. Every unit reads its reference rent from here."""

    _name = "property.rent.index"
    _description = "Rent Index"
    _order = "district_id, unit_type, date_from desc"

    district_id = fields.Many2one("property.district", required=True, index=True)
    unit_type = fields.Selection(UNIT_TYPES, required=True)
    rate = fields.Float(string="Yearly rent per m²", required=True, digits=(12, 2))
    date_from = fields.Date(string="Valid from", required=True, default=fields.Date.context_today)
    date_to = fields.Date(string="Valid to", help="Leave empty while this rate is current.")

    _rate_positive = models.Constraint("CHECK(rate > 0)", "The rate must be more than zero.")

    @api.depends("district_id", "unit_type", "date_from")
    def _compute_display_name(self):
        labels = dict(UNIT_TYPES)
        for index in self:
            index.display_name = "%s / %s (%s)" % (
                index.district_id.name or "", labels.get(index.unit_type, ""), index.date_from or "",
            )

    @api.constrains("district_id", "unit_type", "date_from", "date_to")
    def _check_overlap(self):
        for index in self:
            if index.date_to and index.date_to < index.date_from:
                raise ValidationError(self.env._("'Valid to' must be after 'Valid from'."))
            domain = [
                ("id", "!=", index.id),
                ("district_id", "=", index.district_id.id),
                ("unit_type", "=", index.unit_type),
                "|", ("date_to", "=", False), ("date_to", ">=", index.date_from),
            ]
            if index.date_to:
                domain.append(("date_from", "<=", index.date_to))
            if self.search_count(domain, limit=1):
                raise ValidationError(self.env._(
                    "Another rate already covers these dates for this district and unit type."
                ))

    @api.model
    def _find(self, district, unit_type, date):
        return self.search([
            ("district_id", "=", district.id),
            ("unit_type", "=", unit_type),
            ("date_from", "<=", date),
            "|", ("date_to", "=", False), ("date_to", ">=", date),
        ], limit=1)

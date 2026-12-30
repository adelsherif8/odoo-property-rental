from odoo import api, fields, models


class PropertyBuilding(models.Model):
    _name = "property.building"
    _description = "Building"
    _inherit = ["mail.thread"]
    _order = "name"

    name = fields.Char(required=True, tracking=True)
    district_id = fields.Many2one("property.district", required=True, tracking=True)
    street = fields.Char()
    currency_id = fields.Many2one(
        "res.currency", required=True, default=lambda self: self.env.company.currency_id
    )
    unit_ids = fields.One2many("property.unit", "building_id", string="Units")
    unit_count = fields.Integer(compute="_compute_occupancy")
    rented_count = fields.Integer(compute="_compute_occupancy")
    occupancy = fields.Float(string="Occupancy (%)", compute="_compute_occupancy")
    active = fields.Boolean(default=True)

    @api.depends("unit_ids.state")
    def _compute_occupancy(self):
        for building in self:
            units = building.unit_ids
            rented = units.filtered(lambda u: u.state == "rented")
            building.unit_count = len(units)
            building.rented_count = len(rented)
            building.occupancy = 100.0 * len(rented) / len(units) if units else 0.0

    def action_view_units(self):
        self.ensure_one()
        action = self.env["ir.actions.act_window"]._for_xml_id("property_rental.action_unit")
        action["domain"] = [("building_id", "=", self.id)]
        action["context"] = {"default_building_id": self.id}
        return action


class PropertyDistrict(models.Model):
    _name = "property.district"
    _description = "District"
    _order = "name"

    name = fields.Char(required=True)

    _name_unique = models.Constraint("UNIQUE(name)", "This district already exists.")

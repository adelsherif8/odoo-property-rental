from odoo import api, fields, models

from .rent_index import UNIT_TYPES


class PropertyUnit(models.Model):
    _name = "property.unit"
    _description = "Unit"
    _inherit = ["mail.thread"]
    _order = "building_id, name"

    name = fields.Char(string="Unit number", required=True)
    building_id = fields.Many2one("property.building", required=True, ondelete="cascade", index=True)
    district_id = fields.Many2one(related="building_id.district_id", store=True)
    currency_id = fields.Many2one(related="building_id.currency_id")
    unit_type = fields.Selection(UNIT_TYPES, required=True, default="1br", tracking=True)
    floor = fields.Integer()
    area = fields.Float(string="Area (m²)", required=True, tracking=True)
    contract_ids = fields.One2many("property.contract", "unit_id", string="Contracts")
    current_contract_id = fields.Many2one(
        "property.contract", compute="_compute_state", store=True, string="Current contract"
    )
    tenant_id = fields.Many2one(related="current_contract_id.tenant_id", string="Tenant")
    state = fields.Selection(
        [("available", "Available"), ("rented", "Rented")],
        compute="_compute_state", store=True, string="Status",
    )
    index_id = fields.Many2one("property.rent.index", compute="_compute_reference_rent", string="Index rate used")
    reference_rent = fields.Monetary(compute="_compute_reference_rent", help="Area x today's rate in the rent index.")

    _area_positive = models.Constraint("CHECK(area > 0)", "The area must be more than zero.")
    _name_unique = models.Constraint("UNIQUE(building_id, name)", "This unit number already exists in the building.")

    @api.depends("contract_ids.state")
    def _compute_state(self):
        for unit in self:
            running = unit.contract_ids.filtered(lambda c: c.state == "running")[:1]
            unit.current_contract_id = running
            unit.state = "rented" if running else "available"

    @api.depends("building_id.district_id", "unit_type", "area")
    def _compute_reference_rent(self):
        today = fields.Date.context_today(self)
        for unit in self:
            index = self.env["property.rent.index"]._find(unit.district_id, unit.unit_type, today)
            unit.index_id = index
            unit.reference_rent = index.rate * unit.area

    @api.depends("name", "building_id.name")
    def _compute_display_name(self):
        for unit in self:
            unit.display_name = "%s - %s" % (unit.building_id.name or "", unit.name or "")

    def action_new_contract(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "res_model": "property.contract",
            "view_mode": "form",
            "context": {"default_building_id": self.building_id.id, "default_unit_id": self.id},
        }

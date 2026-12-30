from odoo import api, fields, models


class PropertyPayment(models.Model):
    _name = "property.payment"
    _description = "Rent Payment"
    _order = "date_due, sequence"

    contract_id = fields.Many2one("property.contract", required=True, ondelete="cascade", index=True)
    building_id = fields.Many2one(related="contract_id.building_id", store=True)
    unit_id = fields.Many2one(related="contract_id.unit_id", store=True)
    tenant_id = fields.Many2one(related="contract_id.tenant_id", store=True)
    currency_id = fields.Many2one(related="contract_id.currency_id")
    sequence = fields.Integer(string="No.")
    date_due = fields.Date(string="Due", required=True)
    amount = fields.Monetary(required=True)
    date_paid = fields.Date(string="Paid on")
    state = fields.Selection(
        [("open", "To pay"), ("paid", "Paid")], compute="_compute_state", store=True, string="Status",
    )
    is_late = fields.Boolean(string="Late", compute="_compute_is_late", search="_search_is_late")

    @api.depends("contract_id.name", "sequence")
    def _compute_display_name(self):
        for payment in self:
            payment.display_name = "%s / %s" % (payment.contract_id.name, payment.sequence)

    @api.depends("date_paid")
    def _compute_state(self):
        for payment in self:
            payment.state = "paid" if payment.date_paid else "open"

    @api.depends("date_due", "date_paid")
    def _compute_is_late(self):
        today = fields.Date.context_today(self)
        for payment in self:
            payment.is_late = bool(not payment.date_paid and payment.date_due and payment.date_due < today)

    def _search_is_late(self, operator, value):
        if operator != "in":
            return NotImplemented
        return [("date_paid", "=", False), ("date_due", "<", fields.Date.context_today(self))]

    def action_pay(self):
        self.filtered(lambda p: not p.date_paid).date_paid = fields.Date.context_today(self)

    def action_unpay(self):
        self.date_paid = False

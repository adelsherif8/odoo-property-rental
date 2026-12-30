from dateutil.relativedelta import relativedelta

from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError

# Dubai Decree 43 of 2013: how far the rent is below the index -> the most it may rise at renewal
RENEWAL_BANDS = [(40, 20), (30, 15), (20, 10), (10, 5)]


class PropertyContract(models.Model):
    _name = "property.contract"
    _description = "Rental Contract"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "date_start desc, id desc"

    name = fields.Char(default="New", readonly=True, copy=False)
    building_id = fields.Many2one("property.building", required=True, tracking=True)
    unit_id = fields.Many2one(
        "property.unit", required=True, tracking=True, index=True,
        domain="[('building_id', '=', building_id)]",
    )
    tenant_id = fields.Many2one("res.partner", required=True, tracking=True)
    currency_id = fields.Many2one(related="building_id.currency_id")
    date_start = fields.Date(string="Start", required=True, default=fields.Date.context_today, tracking=True)
    months = fields.Integer(string="Length (months)", required=True, default=12)
    date_end = fields.Date(string="End", compute="_compute_date_end", store=True)
    reference_rent = fields.Monetary(
        string="Reference rent (year)", compute="_compute_reference_rent", store=True,
        help="Taken from the rent index on the start date. Later index changes don't touch signed contracts.",
    )
    agreed_rent = fields.Monetary(
        string="Agreed rent (year)", compute="_compute_agreed_rent", store=True, readonly=False, tracking=True,
        help="Filled with the reference rent. Type over it to enter what was agreed.",
    )
    difference = fields.Float(string="Against index (%)", compute="_compute_difference", store=True)
    max_increase = fields.Integer(string="Allowed increase at renewal (%)", compute="_compute_renewal")
    max_renewal_rent = fields.Monetary(string="Highest renewal rent", compute="_compute_renewal")
    payments_per_year = fields.Selection(
        [("1", "1 payment"), ("2", "2 payments"), ("4", "4 payments"), ("12", "Monthly")],
        string="Payments a year", required=True, default="4",
    )
    payment_ids = fields.One2many("property.payment", "contract_id", string="Payment schedule")
    amount_total = fields.Monetary(string="Contract total", compute="_compute_totals")
    amount_paid = fields.Monetary(string="Paid", compute="_compute_totals")
    amount_due = fields.Monetary(string="Left to pay", compute="_compute_totals")
    renewed_from_id = fields.Many2one("property.contract", string="Renewal of", readonly=True, copy=False)
    state = fields.Selection(
        [("draft", "Draft"), ("confirmed", "Signed"), ("running", "Running"),
         ("expired", "Expired"), ("cancelled", "Cancelled")],
        default="draft", required=True, readonly=True, copy=False, tracking=True, string="Status",
    )

    _months_positive = models.Constraint("CHECK(months > 0)", "The contract must last at least one month.")

    @api.depends("date_start", "months")
    def _compute_date_end(self):
        for contract in self:
            contract.date_end = (
                contract.date_start + relativedelta(months=contract.months, days=-1)
                if contract.date_start and contract.months else False
            )

    @api.depends("unit_id", "unit_id.area", "unit_id.unit_type", "date_start")
    def _compute_reference_rent(self):
        for contract in self:
            if contract.state not in (False, "draft"):
                contract.reference_rent = contract.reference_rent
                continue
            unit = contract.unit_id
            index = self.env["property.rent.index"]
            if unit and contract.date_start:
                index = index._find(unit.district_id, unit.unit_type, contract.date_start)
            contract.reference_rent = index.rate * unit.area

    @api.depends("unit_id")
    def _compute_agreed_rent(self):
        for contract in self:
            if contract.state in (False, "draft"):
                contract.agreed_rent = contract.reference_rent

    @api.depends("reference_rent", "agreed_rent")
    def _compute_difference(self):
        for contract in self:
            reference = contract.reference_rent
            contract.difference = 100.0 * (contract.agreed_rent - reference) / reference if reference else 0.0

    @api.model
    def _allowed_increase(self, rent, reference):
        below = 100.0 * (reference - rent) / reference if reference else 0.0
        return next((rise for limit, rise in RENEWAL_BANDS if below > limit), 0)

    @api.depends("agreed_rent", "reference_rent", "state", "unit_id.reference_rent")
    def _compute_renewal(self):
        """A signed contract is compared with today's index, the same one the Renew button uses."""
        for contract in self:
            draft = contract.state in (False, "draft")
            reference = contract.reference_rent if draft else contract.unit_id.reference_rent
            contract.max_increase = self._allowed_increase(contract.agreed_rent, reference)
            contract.max_renewal_rent = contract.agreed_rent * (100 + contract.max_increase) / 100

    @api.depends("payment_ids.amount", "payment_ids.state")
    def _compute_totals(self):
        for contract in self:
            contract.amount_total = sum(contract.payment_ids.mapped("amount"))
            contract.amount_paid = sum(contract.payment_ids.filtered(lambda p: p.state == "paid").mapped("amount"))
            contract.amount_due = contract.amount_total - contract.amount_paid

    @api.onchange("building_id")
    def _onchange_building_id(self):
        if self.unit_id.building_id != self.building_id:
            self.unit_id = False

    @api.constrains("building_id", "unit_id")
    def _check_unit_building(self):
        for contract in self:
            if contract.unit_id.building_id != contract.building_id:
                raise ValidationError(self.env._("This unit isn't in the chosen building."))

    @api.constrains("unit_id", "date_start", "months", "state")
    def _check_overlap(self):
        for contract in self.filtered(lambda c: c.state in ("confirmed", "running")):
            clash = self.search([
                ("id", "!=", contract.id),
                ("unit_id", "=", contract.unit_id.id),
                ("state", "in", ("confirmed", "running")),
                ("date_start", "<=", contract.date_end),
                ("date_end", ">=", contract.date_start),
            ], limit=1)
            if clash:
                raise ValidationError(self.env._(
                    "%(unit)s is already rented in these dates (%(contract)s).",
                    unit=contract.unit_id.display_name, contract=clash.name,
                ))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get("name", "New") == "New":
                vals["name"] = self.env["ir.sequence"].next_by_code("property.contract") or "New"
        return super().create(vals_list)

    @api.ondelete(at_uninstall=False)
    def _unlink_only_draft(self):
        if self.filtered(lambda c: c.state not in ("draft", "cancelled")):
            raise UserError(self.env._("Cancel the contract before deleting it."))

    def _payment_lines(self):
        """Split the rent evenly. The last payment takes the rounding, so the total is always exact."""
        self.ensure_one()
        step = 12 // int(self.payments_per_year)
        dates = [self.date_start + relativedelta(months=m) for m in range(0, self.months, step)]
        total = self.currency_id.round(self.agreed_rent * self.months / 12)
        weights = [min(step, self.months - m) for m in range(0, self.months, step)]
        amounts = [self.currency_id.round(total * w / self.months) for w in weights]
        amounts[-1] = self.currency_id.round(total - sum(amounts[:-1]))
        return [
            fields.Command.create({"sequence": n, "date_due": date, "amount": amount})
            for n, (date, amount) in enumerate(zip(dates, amounts), start=1)
        ]

    def action_confirm(self):
        today = fields.Date.context_today(self)
        for contract in self:
            if contract.state != "draft":
                raise UserError(self.env._("Only a draft can be signed."))
            if contract.agreed_rent <= 0:
                raise UserError(self.env._("Enter the agreed rent first."))
            contract.payment_ids = [fields.Command.clear()] + contract._payment_lines()
            contract.state = "running" if contract.date_start <= today <= contract.date_end else (
                "expired" if contract.date_end < today else "confirmed")

    def action_cancel(self):
        self.payment_ids.filtered(lambda p: p.state != "paid").unlink()
        self.state = "cancelled"

    def action_renew(self):
        self.ensure_one()
        if self.state not in ("running", "expired"):
            raise UserError(self.env._("Only a running or expired contract can be renewed."))
        start = self.date_end + relativedelta(days=1)
        renewal = self.copy({
            "date_start": start, "renewed_from_id": self.id,
        })
        # The limit uses the index on the renewal date, not the one from when this contract was signed
        rise = self._allowed_increase(self.agreed_rent, renewal.reference_rent)
        renewal.agreed_rent = self.agreed_rent * (100 + rise) / 100
        return {
            "type": "ir.actions.act_window", "res_model": "property.contract",
            "view_mode": "form", "res_id": renewal.id,
        }

    @api.model
    def _cron_update_states(self):
        """Every night: start signed contracts, end finished ones and remind about the ones ending soon."""
        today = fields.Date.context_today(self)
        self.search([("state", "in", ("confirmed", "running")), ("date_end", "<", today)]).state = "expired"
        self.search([("state", "=", "confirmed"), ("date_start", "<=", today)]).state = "running"
        ending = self.search([("state", "=", "running"), ("date_end", "<=", today + relativedelta(days=90))])
        for contract in ending.filtered(lambda c: not c.activity_ids):
            contract.activity_schedule(
                "mail.mail_activity_data_todo", date_deadline=contract.date_end - relativedelta(days=60)
                if contract.date_end - relativedelta(days=60) > today else today,
                summary=self.env._("Contract ends %s: renew or give notice", contract.date_end),
                user_id=contract.create_uid.id,
            )

    @api.model
    def _demo_setup(self, factors):
        """Demo data only: agree the rents, sign the contracts and mark most of the past payments as paid."""
        today = fields.Date.context_today(self)
        for contract_id, factor in factors.items():
            contract = self.browse(contract_id)
            contract.agreed_rent = round(contract.reference_rent * factor, -2)
            contract.action_confirm()
            past = contract.payment_ids.filtered(lambda p: p.date_due < today).sorted("date_due")
            for payment in past[:-1] if contract_id % 4 == 0 else past:
                payment.date_paid = payment.date_due

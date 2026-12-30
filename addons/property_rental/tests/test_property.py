from dateutil.relativedelta import relativedelta

from odoo import fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import Form, TransactionCase, new_test_user, tagged


@tagged("post_install", "-at_install")
class TestPropertyRental(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.today = fields.Date.today()
        cls.district = cls.env["property.district"].create({"name": "Test District"})
        cls.old_rate, cls.rate = cls.env["property.rent.index"].create([
            {"district_id": cls.district.id, "unit_type": "1br", "rate": 800,
             "date_from": cls.today - relativedelta(years=3), "date_to": cls.today - relativedelta(days=101)},
            {"district_id": cls.district.id, "unit_type": "1br", "rate": 1000,
             "date_from": cls.today - relativedelta(days=100)},
        ])
        cls.building, cls.other = cls.env["property.building"].create([
            {"name": "A", "district_id": cls.district.id}, {"name": "B", "district_id": cls.district.id}])
        cls.unit, cls.unit2 = cls.env["property.unit"].create([
            {"name": "101", "building_id": cls.building.id, "unit_type": "1br", "area": 100},
            {"name": "102", "building_id": cls.building.id, "unit_type": "1br", "area": 50}])
        cls.tenant = cls.env["res.partner"].create({"name": "Tenant"})

    def _contract(self, **vals):
        return self.env["property.contract"].create({
            "building_id": self.building.id, "unit_id": self.unit.id, "tenant_id": self.tenant.id,
            "date_start": self.today, **vals})

    def test_reference_rent_follows_index_and_date(self):
        self.assertEqual(self.unit.reference_rent, 100000)
        self.assertEqual(self._contract().reference_rent, 100000)
        self.assertEqual(self._contract(date_start=self.today - relativedelta(days=200)).reference_rent, 80000)

    def test_agreed_rent_is_manual(self):
        self.assertEqual(self._contract().agreed_rent, 100000)
        contract = self._contract(agreed_rent=91000)
        self.assertEqual(contract.agreed_rent, 91000)
        self.assertAlmostEqual(contract.difference, -9)

    def test_signed_contract_keeps_its_reference(self):
        contract = self._contract()
        contract.action_confirm()
        self.unit.area = 200
        self.assertEqual(contract.reference_rent, 100000)

    def test_form_filters_units_by_building(self):
        with Form(self.env["property.contract"]) as form:
            form.building_id = self.building
            form.unit_id = self.unit
            form.building_id = self.other
            self.assertFalse(form.unit_id)
            form.building_id = self.building
            form.unit_id = self.unit
            form.tenant_id = self.tenant
            self.assertEqual(form.agreed_rent, 100000)
        with self.assertRaises(ValidationError):
            self._contract(building_id=self.other.id)

    def test_schedule_is_exact(self):
        for months, times in [(12, "4"), (12, "12"), (7, "4"), (18, "2"), (13, "1"), (1, "12")]:
            contract = self._contract(months=months, payments_per_year=times, agreed_rent=99999.99,
                                      unit_id=self.unit2.id)
            contract.action_confirm()
            total = contract.currency_id.round(99999.99 * months / 12)
            self.assertAlmostEqual(contract.amount_total, total, 2, msg=f"{months} {times}")
            self.assertEqual(contract.payment_ids[0].date_due, contract.date_start)
            self.assertLessEqual(max(contract.payment_ids.mapped("date_due")), contract.date_end)
            self.assertTrue(all(p.amount > 0 for p in contract.payment_ids))
            contract.action_cancel()

    def test_no_double_booking(self):
        first = self._contract()
        first.action_confirm()
        self.assertEqual(self.unit.state, "rented")
        self.assertEqual(self.building.occupancy, 50)
        clash = self._contract(date_start=self.today + relativedelta(months=11))
        with self.assertRaises(ValidationError):
            clash.action_confirm()
        after = self._contract(date_start=first.date_end + relativedelta(days=1))
        after.action_confirm()
        self.assertEqual(after.state, "confirmed")

    def test_renewal_limits(self):
        for agreed, rise in [(100000, 0), (90000, 0), (89000, 5), (80000, 5), (79000, 10), (70000, 10),
                             (69000, 15), (60000, 15), (59000, 20)]:
            self.assertEqual(self._contract(agreed_rent=agreed).max_increase, rise, agreed)

    def test_renew(self):
        contract = self._contract(agreed_rent=75000)
        contract.action_confirm()
        renewal = self.env["property.contract"].browse(contract.action_renew()["res_id"])
        self.assertEqual(renewal.date_start, contract.date_end + relativedelta(days=1))
        self.assertEqual(renewal.agreed_rent, 82500)
        self.assertEqual(renewal.state, "draft")
        self.assertFalse(renewal.payment_ids)

    def test_limit_shown_matches_renew_button(self):
        contract = self._contract(date_start=self.today - relativedelta(days=300), agreed_rent=78000)
        self.assertEqual(contract.max_increase, 0)
        contract.action_confirm()
        self.assertEqual(contract.max_increase, 10)
        renewal = self.env["property.contract"].browse(contract.action_renew()["res_id"])
        self.assertAlmostEqual(renewal.agreed_rent, contract.max_renewal_rent)

    def test_nightly_job(self):
        contract = self._contract(date_start=self.today + relativedelta(days=5), months=2)
        contract.action_confirm()
        self.assertEqual(contract.state, "confirmed")
        contract.date_start = self.today
        self.env["property.contract"]._cron_update_states()
        self.assertEqual(contract.state, "running")
        self.assertEqual(len(contract.activity_ids), 1)
        self.env["property.contract"]._cron_update_states()
        self.assertEqual(len(contract.activity_ids), 1)
        contract.date_start = self.today - relativedelta(months=6)
        self.env["property.contract"]._cron_update_states()
        self.assertEqual(contract.state, "expired")
        self.assertEqual(self.unit.state, "available")

    def test_payments_and_late(self):
        contract = self._contract(date_start=self.today - relativedelta(days=95))
        contract.action_confirm()
        late = self.env["property.payment"].search([("contract_id", "=", contract.id), ("is_late", "=", True)])
        self.assertEqual(len(late), 2)
        late[0].action_pay()
        self.assertEqual(contract.amount_paid, 25000)
        self.assertFalse(late[0].is_late)
        with self.assertRaises(UserError):
            contract.unlink()

    def test_index_dates_cannot_overlap(self):
        with self.assertRaises(ValidationError):
            self.env["property.rent.index"].create({
                "district_id": self.district.id, "unit_type": "1br", "rate": 900, "date_from": self.today})

    def test_agent_cannot_change_the_index(self):
        agent = new_test_user(self.env, "agent_test", groups="property_rental.group_property_user")
        contract = self._contract().with_user(agent)
        contract.action_confirm()
        contract.payment_ids[0].action_pay()
        contract.action_cancel()
        with self.assertRaises(AccessError):
            self.rate.with_user(agent).rate = 1

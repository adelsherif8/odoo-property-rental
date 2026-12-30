# Property Rental for Odoo 19

A demo Odoo module: buildings, units, rental contracts, a central rent index and payment schedules.
All sample data is invented.

- Choose a building and the unit list shows only its units.
- The reference rent comes from one rent index: district + unit type + date, times the area.
- The agreed rent starts from the reference and can be typed over. Signed contracts keep their numbers.
- Signing builds the payment schedule (1, 2, 4 or 12 payments a year), exact to the last cent.
- A unit can't be rented twice for the same dates.
- Renewals follow the increase bands of Dubai Decree 43 of 2013. Check current rules before real use.
- A nightly job starts and ends contracts, and creates a reminder 90 days before the end.
- Agents can manage contracts; only managers can change buildings, units and the index.

## Screens
| Contract and payment schedule | Units by building |
|---|---|
| ![Contract](docs/contract.png) | ![Units](docs/units.png) |
| **New contract: rent filled from the index** | **Payments by month** |
| ![New contract](docs/new-contract.png) | ![Payments](docs/payments.png) |

## Run it
Needs Python 3.12 and PostgreSQL.

    git clone --depth 1 -b 19.0 https://github.com/odoo/odoo.git odoo-src
    python3.12 -m venv .venv && .venv/bin/pip install -r odoo-src/requirements.txt
    .venv/bin/python odoo-src/odoo-bin -c odoo.conf --with-demo -i property_rental   # first time only
    ./start.sh        # http://127.0.0.1:8069
    ./test.sh         # 13 automated tests, in their own database

The code is in [`addons/property_rental`](addons/property_rental).

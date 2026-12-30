#!/bin/sh
cd "$(dirname "$0")"
.venv/bin/python odoo-src/odoo-bin -c odoo.conf -d property_test -i property_rental -u property_rental --test-tags /property_rental --stop-after-init --http-port 8071 2>&1 | grep -E "ERROR|FAIL|Error|tests in"

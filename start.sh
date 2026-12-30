#!/bin/sh
cd "$(dirname "$0")"
echo "http://127.0.0.1:8069"
exec .venv/bin/python odoo-src/odoo-bin -c odoo.conf -u property_rental

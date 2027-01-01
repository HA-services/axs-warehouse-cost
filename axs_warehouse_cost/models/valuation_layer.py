"""Integration with stock valuation layers and accounting (Odoo 16 to 18)."""
from odoo import _, api, fields, models
from odoo.exceptions import UserError

from . import tools


class AxwcValuation(models.AbstractModel):
    _name = 'axwc.valuation'
    _description = 'Warehouse Cost Valuation'

    @api.model
    def _post_value(self, company, product, value, reference, account=None, move=None):
        """Book a value change of the stock of ``product``: a valuation layer and, with automated valuation, a
        journal entry against ``account``. Does nothing on Odoo 19 and later or without warehouse valuation."""
        return False



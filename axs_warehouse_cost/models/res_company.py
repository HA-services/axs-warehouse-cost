from odoo import fields, models


class ResCompany(models.Model):
    _inherit = 'res.company'

    axwc_enabled = fields.Boolean('Warehouse Costing')
    axwc_accounting = fields.Boolean(
        'Value Stock at Warehouse Cost',
        help='Deliveries and other outgoing moves are valued at the average cost of their warehouse, the product cost '
             'is kept equal to the average of all warehouses, and cost adjustments and transfer landed costs are '
             'posted to accounting.')
    axwc_approval = fields.Boolean('Approve Cost Adjustments')
    axwc_adjust_account_id = fields.Many2one(
        'account.account', string='Cost Adjustment Account',
        help='Counterpart of cost adjustments and transfer landed costs when stock is valued in accounting.')

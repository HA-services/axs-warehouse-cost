from odoo import api, fields, models


class PurchaseOrder(models.Model):
    _inherit = 'purchase.order'

    axwc_warehouse_id = fields.Many2one(
        'stock.warehouse', string='Warehouse', compute='_compute_axwc_warehouse', inverse='_inverse_axwc_warehouse',
        domain="[('company_id', '=', company_id)]",
        help='Warehouse that receives the goods; its average cost is updated by the receipt.')

    @api.depends('picking_type_id')
    def _compute_axwc_warehouse(self):
        for order in self:
            order.axwc_warehouse_id = order.picking_type_id.warehouse_id

    @api.onchange('axwc_warehouse_id')
    def _onchange_axwc_warehouse(self):
        self._inverse_axwc_warehouse()

    def _inverse_axwc_warehouse(self):
        for order in self:
            warehouse = order.axwc_warehouse_id
            if warehouse and order.picking_type_id.warehouse_id != warehouse and warehouse.in_type_id:
                order.picking_type_id = warehouse.in_type_id


class PurchaseOrderLine(models.Model):
    _inherit = 'purchase.order.line'

    axwc_warehouse_id = fields.Many2one(related='order_id.axwc_warehouse_id', string='Warehouse')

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
        if not company.axwc_accounting or tools.is_zero(value, company.currency_id.rounding):
            return False
        product = product.with_company(company)
        layer = self.env['stock.valuation.layer'].sudo().with_context(axwc_skip=True).create({
            'company_id': company.id,
            'product_id': product.id,
            'quantity': 0.0,
            'unit_cost': 0.0,
            'value': company.currency_id.round(value),
            'description': reference,
            'stock_move_id': move.id if move else False,
        })
        if product.valuation == 'real_time':
            accounts = product.product_tmpl_id.get_product_accounts()
            counterpart = account or company.axwc_adjust_account_id
            if not counterpart:
                raise UserError(_('Set the Cost Adjustment Account in the Inventory settings to post %s.', reference))
            valuation_account = accounts.get('stock_valuation')
            journal = accounts.get('stock_journal')
            if not valuation_account or not journal:
                raise UserError(_('Set the stock valuation account and journal of the category of %s.',
                                  product.display_name))
            amount = abs(company.currency_id.round(value))
            debit_account, credit_account = (valuation_account, counterpart) if value > 0 \
                else (counterpart, valuation_account)
            entry = self.env['account.move'].sudo().with_company(company).create({
                'journal_id': journal.id,
                'company_id': company.id,
                'ref': reference,
                'date': fields.Date.context_today(self),
                'move_type': 'entry',
                'stock_valuation_layer_ids': [(6, 0, layer.ids)],
                'line_ids': [
                    (0, 0, {'name': reference, 'account_id': debit_account.id, 'debit': amount, 'credit': 0.0,
                            'product_id': product.id}),
                    (0, 0, {'name': reference, 'account_id': credit_account.id, 'debit': 0.0, 'credit': amount,
                            'product_id': product.id}),
                ],
            })
            entry._post()
        return layer
        return False


class ProductProduct(models.Model):
    _inherit = 'product.product'

    def _prepare_out_svl_vals(self, quantity, company, *args, **kwargs):
        vals = super()._prepare_out_svl_vals(quantity, company, *args, **kwargs)
        cost = self.env.context.get('axwc_out_cost')
        if cost is not None and self.cost_method == 'average':
            currency = (company or self.env.company).currency_id
            vals['unit_cost'] = cost
            vals['value'] = currency.round(vals['quantity'] * cost)
            vals.pop('rounding_adjustment', None)
        return vals


class StockValuationLayer(models.Model):
    _inherit = 'stock.valuation.layer'

    @api.model_create_multi
    def create(self, vals_list):
        layers = super().create(vals_list)
        if self.env.context.get('axwc_skip'):
            return layers
        entries = []
        for layer in layers:
            move = layer.stock_move_id
            company = layer.company_id
            if not move or not company.axwc_enabled or layer.quantity or not layer.value:
                continue
            if move.state != 'done' or not tools.is_storable(layer.product_id):
                continue
            warehouse = move.location_dest_id.warehouse_id if move.location_dest_id.usage == 'internal' else None
            if warehouse is None:
                continue
            landed = 'stock_landed_cost_id' in layer._fields and layer.stock_landed_cost_id
            entries.append({
                'company': company, 'product': layer.product_id, 'warehouse': warehouse, 'kind': 'value',
                'value': layer.value, 'move': move, 'entry_type': 'landed' if landed else 'price_difference',
                'reason': layer.description,
                'reference': landed.name if landed else (move.picking_id.name or move.reference),
            })
        if entries:
            self.env['axwc.position']._apply(entries)
        return layers


class StockValuationLayerRevaluation(models.TransientModel):
    _inherit = 'stock.valuation.layer.revaluation'

    axwc_enabled = fields.Boolean(compute='_compute_axwc_enabled')
    axwc_warehouse_id = fields.Many2one(
        'stock.warehouse', string='Warehouse',
        help='The warehouse whose cost changes. Leave empty to share the value by quantity between warehouses.')

    @api.depends('company_id')
    def _compute_axwc_enabled(self):
        for wizard in self:
            wizard.axwc_enabled = wizard.company_id.axwc_enabled

    def action_validate_revaluation(self):
        company = self.company_id
        product = self.product_id
        added = self.added_value
        reason = self.reason
        warehouse = self.axwc_warehouse_id
        res = super(StockValuationLayerRevaluation, self.with_context(axwc_skip=True)).action_validate_revaluation()
        if company.axwc_enabled:
            positions = self.env['axwc.position'].sudo().search([
                ('company_id', '=', company.id), ('product_id', '=', product.id), ('quantity', '>', 0)])
            if warehouse:
                positions = positions.filtered(lambda p: p.warehouse_id == warehouse)
                if not positions:
                    raise UserError(_('%s has no stock in %s.', product.display_name, warehouse.name))
            total = sum(positions.mapped('quantity'))
            entries = []
            for position in positions:
                entries.append({
                    'company': company, 'product': product, 'warehouse': position.warehouse_id, 'kind': 'value',
                    'value': added * position.quantity / total if total else 0.0, 'entry_type': 'revaluation',
                    'reason': reason, 'reference': _('Revaluation'),
                })
            self.env['axwc.position']._apply(entries)
        return res

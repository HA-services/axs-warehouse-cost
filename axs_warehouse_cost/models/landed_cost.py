from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

from . import tools


class TransferLandedCost(models.Model):
    _name = 'axwc.landed.cost'
    _description = 'Transfer Landed Cost'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'id desc'

    name = fields.Char('Reference', default=lambda self: _('New'), readonly=True, copy=False)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company, index=True)
    currency_id = fields.Many2one(related='company_id.currency_id')
    date = fields.Date(default=fields.Date.context_today, required=True)
    state = fields.Selection([('draft', 'Draft'), ('done', 'Posted'), ('cancel', 'Cancelled')],
                             default='draft', required=True, tracking=True, copy=False)
    picking_ids = fields.Many2many(
        'stock.picking', string='Transfers', copy=False,
        domain="[('state', '=', 'done'), ('company_id', '=', company_id)]",
        help='Done transfers that moved goods between warehouses.')
    cost_line_ids = fields.One2many('axwc.landed.cost.line', 'landed_cost_id', string='Costs', copy=True)
    split_line_ids = fields.One2many('axwc.landed.cost.split', 'landed_cost_id', string='Allocation', copy=False)
    amount_total = fields.Monetary('Total', compute='_compute_amount_total', store=True)
    account_id = fields.Many2one('account.account', string='Counterpart Account',
                                 help='Account credited with the costs, for example freight to pay.')
    accounting = fields.Boolean(compute='_compute_accounting')
    note = fields.Text()

    @api.depends('cost_line_ids.amount')
    def _compute_amount_total(self):
        for cost in self:
            cost.amount_total = sum(cost.cost_line_ids.mapped('amount'))

    @api.depends('company_id')
    def _compute_accounting(self):
        for cost in self:
            cost.accounting = tools.has_layers(self.env) and cost.company_id.axwc_accounting

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get('name') or vals['name'] == _('New'):
                vals['name'] = self.env['ir.sequence'].next_by_code('axwc.landed.cost') or _('New')
        return super().create(vals_list)

    def unlink(self):
        if any(cost.state == 'done' for cost in self):
            raise UserError(_('Posted landed costs cannot be deleted.'))
        return super().unlink()

    def _arrivals(self):
        """Transfer-in history of the transfers: what arrived in which warehouse at which value."""
        self.ensure_one()
        return self.env['axwc.history'].sudo().search([
            ('move_id.picking_id', 'in', self.picking_ids.ids), ('entry_type', '=', 'transfer_in'),
            ('company_id', '=', self.company_id.id)])

    def action_compute(self):
        for cost in self:
            if cost.state != 'draft':
                raise UserError(_('%s is already posted.', cost.name))
            arrivals = cost._arrivals()
            if not arrivals:
                raise UserError(_('The selected transfers did not move goods between warehouses.'))
            values = []
            for line in cost.cost_line_ids:
                if line.split_method == 'quantity':
                    weights = [a.quantity for a in arrivals]
                elif line.split_method == 'value':
                    weights = [a.value for a in arrivals]
                else:
                    weights = [1.0 for _a in arrivals]
                total = sum(weights) or 1.0
                remaining = line.amount
                for index, (arrival, weight) in enumerate(zip(arrivals, weights)):
                    share = cost.currency_id.round(line.amount * weight / total)
                    if index == len(arrivals) - 1:
                        share = cost.currency_id.round(remaining)
                    remaining -= share
                    values.append((0, 0, {
                        'cost_line_id': line.id,
                        'history_id': arrival.id,
                        'product_id': arrival.product_id.id,
                        'warehouse_id': arrival.warehouse_id.id,
                        'quantity': arrival.quantity,
                        'former_value': arrival.value,
                        'additional_cost': share,
                    }))
            cost.split_line_ids = [(5, 0, 0)] + values
        return True

    def action_validate(self):
        for cost in self:
            if cost.state != 'draft':
                raise UserError(_('%s is already posted.', cost.name))
            if not cost.cost_line_ids:
                raise UserError(_('Add the costs to allocate.'))
            cost.action_compute()
            entries = []
            for split in cost.split_line_ids:
                entries.append({
                    'company': cost.company_id, 'product': split.product_id, 'warehouse': split.warehouse_id,
                    'kind': 'value', 'value': split.additional_cost, 'entry_type': 'landed',
                    'reason': split.cost_line_id.name, 'reference': cost.name, 'landed_cost': cost,
                    'move': split.history_id.move_id,
                })
            self.env['axwc.position']._apply(entries)
            if cost.accounting:
                totals = {}
                for split in cost.split_line_ids:
                    key = (split.product_id, split.history_id.move_id)
                    totals[key] = totals.get(key, 0.0) + split.additional_cost
                for (product, move), amount in totals.items():
                    self.env['axwc.valuation']._post_value(cost.company_id, product, amount, cost.name,
                                                           cost.account_id, move)
            cost.state = 'done'
        return True

    def action_cancel(self):
        if any(cost.state == 'done' for cost in self):
            raise UserError(_('Posted landed costs cannot be cancelled.'))
        self.write({'state': 'cancel'})
        return True


class TransferLandedCostLine(models.Model):
    _name = 'axwc.landed.cost.line'
    _description = 'Transfer Landed Cost Line'

    landed_cost_id = fields.Many2one('axwc.landed.cost', required=True, ondelete='cascade', index=True)
    currency_id = fields.Many2one(related='landed_cost_id.currency_id')
    name = fields.Char('Description', required=True)
    amount = fields.Monetary(required=True)
    split_method = fields.Selection([
        ('quantity', 'By quantity'),
        ('value', 'By value'),
        ('equal', 'Equally'),
    ], default='quantity', required=True)

    @api.constrains('amount')
    def _check_amount(self):
        for line in self:
            if line.amount <= 0:
                raise ValidationError(_('A landed cost must be above zero.'))


class TransferLandedCostSplit(models.Model):
    _name = 'axwc.landed.cost.split'
    _description = 'Transfer Landed Cost Allocation'

    landed_cost_id = fields.Many2one('axwc.landed.cost', required=True, ondelete='cascade', index=True)
    currency_id = fields.Many2one(related='landed_cost_id.currency_id')
    cost_line_id = fields.Many2one('axwc.landed.cost.line', string='Cost', ondelete='cascade')
    history_id = fields.Many2one('axwc.history', ondelete='set null')
    product_id = fields.Many2one('product.product', readonly=True)
    warehouse_id = fields.Many2one('stock.warehouse', readonly=True)
    quantity = fields.Float(digits='Product Unit of Measure', readonly=True)
    former_value = fields.Monetary(readonly=True)
    additional_cost = fields.Monetary(readonly=True)

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

from . import tools


class CostAdjustment(models.Model):
    _name = 'axwc.adjustment'
    _description = 'Warehouse Cost Adjustment'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'id desc'

    name = fields.Char('Reference', default=lambda self: _('New'), readonly=True, copy=False)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company, index=True)
    currency_id = fields.Many2one(related='company_id.currency_id')
    date = fields.Date(default=fields.Date.context_today, required=True)
    reason = fields.Char(required=True, tracking=True)
    state = fields.Selection([
        ('draft', 'Draft'),
        ('to_approve', 'To Approve'),
        ('done', 'Applied'),
        ('rejected', 'Rejected'),
        ('cancel', 'Cancelled'),
    ], default='draft', required=True, tracking=True, copy=False)
    requested_by_id = fields.Many2one('res.users', default=lambda self: self.env.user, readonly=True,
                                      string='Requested By')
    approved_by_id = fields.Many2one('res.users', readonly=True, copy=False, string='Approved By')
    line_ids = fields.One2many('axwc.adjustment.line', 'adjustment_id', string='Lines', copy=True)
    account_id = fields.Many2one('account.account', string='Counterpart Account',
                                 help='Defaults to the Cost Adjustment Account of the settings.')
    accounting = fields.Boolean(compute='_compute_accounting')
    value_change = fields.Monetary(compute='_compute_value_change')
    history_ids = fields.One2many('axwc.history', 'adjustment_id')

    @api.depends('company_id')
    def _compute_accounting(self):
        for adjustment in self:
            adjustment.accounting = tools.has_layers(self.env) and adjustment.company_id.axwc_accounting

    @api.depends('line_ids.value_change')
    def _compute_value_change(self):
        for adjustment in self:
            adjustment.value_change = sum(adjustment.line_ids.mapped('value_change'))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get('name') or vals['name'] == _('New'):
                vals['name'] = self.env['ir.sequence'].next_by_code('axwc.adjustment') or _('New')
        return super().create(vals_list)

    def unlink(self):
        if any(adjustment.state == 'done' for adjustment in self):
            raise UserError(_('Applied cost adjustments cannot be deleted.'))
        return super().unlink()

    def _approvers(self):
        group = self.env.ref('axs_warehouse_cost.group_axwc_manager')
        if 'all_user_ids' in group._fields:
            users = group.all_user_ids
        elif 'user_ids' in group._fields:
            users = group.user_ids
        else:
            users = group.users
        # Users may not read the companies of other users in a multi-company database.
        company = self.company_id.id
        return users.sudo().filtered(lambda u: company in u.company_ids.ids and not u.share).sudo(False)

    def _check_lines(self):
        for adjustment in self:
            if not adjustment.line_ids:
                raise UserError(_('Add at least one product to %s.', adjustment.name))
            if adjustment.company_id != self.env.company and adjustment.company_id not in self.env.user.company_ids:
                raise UserError(_('You cannot adjust costs of %s.', adjustment.company_id.name))

    def action_submit(self):
        self._check_lines()
        for adjustment in self:
            if not adjustment.company_id.axwc_approval or self.env.user.has_group('axs_warehouse_cost.group_axwc_manager'):
                adjustment._apply()
                continue
            adjustment.state = 'to_approve'
            approvers = adjustment._approvers()
            for user in approvers:
                adjustment.activity_schedule(
                    'mail.mail_activity_data_todo', user_id=user.id,
                    summary=_('Approve cost adjustment %s', adjustment.name))
            adjustment.message_post(
                body=_('Cost adjustment submitted for approval: %s', adjustment.reason),
                partner_ids=approvers.partner_id.ids)
        return True

    def action_approve(self):
        if not self.env.user.has_group('axs_warehouse_cost.group_axwc_manager'):
            raise UserError(_('Only warehouse costing managers can approve cost adjustments.'))
        for adjustment in self.filtered(lambda a: a.state == 'to_approve'):
            adjustment._apply()
        return True

    def action_reject(self):
        if not self.env.user.has_group('axs_warehouse_cost.group_axwc_manager'):
            raise UserError(_('Only warehouse costing managers can reject cost adjustments.'))
        for adjustment in self.filtered(lambda a: a.state == 'to_approve'):
            adjustment.state = 'rejected'
            adjustment.activity_ids.unlink()
            adjustment.message_post(body=_('Cost adjustment rejected.'),
                                    partner_ids=adjustment.requested_by_id.partner_id.ids)
        return True

    def action_cancel(self):
        for adjustment in self:
            if adjustment.state == 'done':
                raise UserError(_('Applied cost adjustments cannot be cancelled.'))
            adjustment.state = 'cancel'
            adjustment.activity_ids.unlink()
        return True

    def action_draft(self):
        self.filtered(lambda a: a.state in ('rejected', 'cancel')).write({'state': 'draft'})
        return True

    def _apply(self):
        self.ensure_one()
        if self.state not in ('draft', 'to_approve'):
            raise UserError(_('%s has already been processed.', self.name))
        company = self.company_id
        Position = self.env['axwc.position']
        Valuation = self.env['axwc.valuation']
        for line in self.line_ids:
            histories = Position._apply([{
                'company': company, 'product': line.product_id, 'warehouse': line.warehouse_id, 'kind': 'set',
                'cost': line.new_cost, 'entry_type': 'manual', 'reason': self.reason, 'reference': self.name,
                'adjustment': self,
            }])
            line.write({'applied_cost_before': histories.cost_before, 'applied_value': histories.value})
            if tools.has_layers(self.env) and company.axwc_accounting and histories.value:
                Valuation._post_value(company, line.product_id, histories.value,
                                      '%s - %s' % (self.name, self.reason), self.account_id)
        self.write({'state': 'done', 'approved_by_id': self.env.user.id})
        self.activity_ids.action_feedback(feedback=_('Applied'))
        if self.requested_by_id != self.env.user:
            self.message_post(body=_('Cost adjustment approved and applied.'),
                              partner_ids=self.requested_by_id.partner_id.ids)


class CostAdjustmentLine(models.Model):
    _name = 'axwc.adjustment.line'
    _description = 'Warehouse Cost Adjustment Line'

    adjustment_id = fields.Many2one('axwc.adjustment', required=True, ondelete='cascade', index=True)
    company_id = fields.Many2one(related='adjustment_id.company_id')
    currency_id = fields.Many2one(related='adjustment_id.currency_id')
    product_id = fields.Many2one('product.product', required=True)
    warehouse_id = fields.Many2one('stock.warehouse', required=True, domain="[('company_id', '=', company_id)]")
    quantity = fields.Float(compute='_compute_current', digits='Product Unit of Measure')
    current_cost = fields.Float('Current Cost', compute='_compute_current')
    new_cost = fields.Float('New Cost', required=True)
    value_change = fields.Monetary(compute='_compute_current')
    applied_cost_before = fields.Float('Cost Before', readonly=True, copy=False)
    applied_value = fields.Monetary('Value Booked', readonly=True, copy=False)

    @api.depends('product_id', 'warehouse_id', 'new_cost', 'company_id')
    def _compute_current(self):
        positions = self.env['axwc.position'].search([
            ('product_id', 'in', self.product_id.ids), ('warehouse_id', 'in', self.warehouse_id.ids)])
        index = {(p.company_id.id, p.product_id.id, p.warehouse_id.id): p for p in positions}
        for line in self:
            position = index.get((line.company_id.id, line.product_id.id, line.warehouse_id.id))
            if line.adjustment_id.state == 'done':
                line.current_cost = line.applied_cost_before
                line.quantity = position.quantity if position else 0.0
                line.value_change = line.applied_value
                continue
            line.quantity = position.quantity if position else 0.0
            line.current_cost = position.average_cost if position else 0.0
            line.value_change = (line.new_cost - line.current_cost) * line.quantity if line.quantity > 0 else 0.0

    @api.constrains('new_cost')
    def _check_cost(self):
        for line in self:
            if line.new_cost < 0:
                raise ValidationError(_('A cost cannot be negative.'))

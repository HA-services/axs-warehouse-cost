from collections import defaultdict

from odoo import _, api, fields, models

from . import tools

ENTRY_TYPES = [
    ('opening', 'Opening Balance'),
    ('receipt', 'Receipt'),
    ('return', 'Customer Return'),
    ('delivery', 'Delivery'),
    ('transfer_in', 'Transfer In'),
    ('transfer_out', 'Transfer Out'),
    ('adjustment', 'Inventory Adjustment'),
    ('production', 'Production'),
    ('landed', 'Landed Cost'),
    ('price_difference', 'Price Correction'),
    ('revaluation', 'Revaluation'),
    ('manual', 'Cost Adjustment'),
    ('other', 'Other'),
]


class WarehouseCost(models.Model):
    """Quantity, value and average cost of a product in a warehouse."""
    _name = 'axwc.position'
    _description = 'Warehouse Cost'
    _order = 'product_id, warehouse_id'
    _rec_name = 'product_id'

    company_id = fields.Many2one('res.company', required=True, index=True)
    currency_id = fields.Many2one(related='company_id.currency_id')
    product_id = fields.Many2one('product.product', required=True, index=True, ondelete='cascade')
    product_tmpl_id = fields.Many2one(related='product_id.product_tmpl_id', store=True, index=True)
    categ_id = fields.Many2one(related='product_id.categ_id', store=True, string='Product Category')
    uom_id = fields.Many2one(related='product_id.uom_id', string='Unit')
    warehouse_id = fields.Many2one('stock.warehouse', index=True, ondelete='cascade',
                                   help='Empty for internal locations outside any warehouse.')
    quantity = fields.Float(digits='Product Unit of Measure', readonly=True)
    value = fields.Monetary(readonly=True)
    average_cost = fields.Float('Average Cost', readonly=True, group_operator='avg')
    company_cost = fields.Float('Company Cost', compute='_compute_company_cost',
                                help='Cost of the product for the whole company.')
    difference_percent = fields.Float('Difference (%)', compute='_compute_company_cost',
                                      help='Warehouse cost compared with the cost for the whole company.')
    last_date = fields.Datetime('Last Change', readonly=True)
    history_ids = fields.One2many('axwc.history', 'position_id', string='History')

    _sql_constraints = [
        ('axwc_position_unique', 'unique(company_id, product_id, warehouse_id)',
         'A product has one cost per warehouse.'),
    ]

    @api.depends('product_id', 'average_cost', 'company_id')
    def _compute_company_cost(self):
        for position in self:
            cost = position.product_id.with_company(position.company_id).standard_price
            position.company_cost = cost
            position.difference_percent = (position.average_cost - cost) / cost * 100.0 if cost else 0.0

    def action_view_history(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('axs_warehouse_cost.action_axwc_history')
        action['domain'] = [('position_id', '=', self.id)]
        action['context'] = {}
        return action

    # ------------------------------------------------------------------ engine

    @api.model
    def _get_positions(self, keys):
        """Positions for ``(company_id, product_id, warehouse_id)`` keys, created when missing."""
        keys = set(keys)
        if not keys:
            return {}
        domain = ['|'] * (len({k[0] for k in keys}) - 1)
        for company_id in {k[0] for k in keys}:
            domain += ['&', ('company_id', '=', company_id),
                       ('product_id', 'in', list({k[1] for k in keys if k[0] == company_id}))]
        found = {(p.company_id.id, p.product_id.id, p.warehouse_id.id or False): p
                 for p in self.sudo().search(domain)}
        missing = [k for k in keys if k not in found]
        if missing:
            created = self.sudo().create([{'company_id': c, 'product_id': p, 'warehouse_id': w}
                                          for c, p, w in missing])
            for key, position in zip(missing, created):
                found[key] = position
        return found

    @api.model
    def _apply(self, entries):
        """Apply ledger entries in order and return the history records.

        Each entry is a dict with ``company``, ``product``, ``warehouse`` (records), ``kind`` (``in``, ``out``,
        ``value`` or ``set``), ``quantity`` (positive), ``unit_cost`` (for ``in``, optional for ``out``),
        ``value`` (for ``value``), ``cost`` (for ``set``), ``entry_type`` and optional ``move``, ``date``,
        ``reason``, ``reference``, ``adjustment``, ``landed_cost``.
        """
        if not entries:
            return self.env['axwc.history']
        positions = self._get_positions(
            (e['company'].id, e['product'].id, e['warehouse'].id or False) for e in entries)
        state = {key: [p.quantity, p.value, p.average_cost] for key, p in positions.items()}
        history_values = []
        now = fields.Datetime.now()
        last_unit = 0.0
        for entry in entries:
            key = (entry['company'].id, entry['product'].id, entry['warehouse'].id or False)
            position = positions[key]
            currency = entry['company'].currency_id
            rounding = tools.uom_rounding(entry['product'])
            qty0, value0, cost0 = state[key]
            kind = entry['kind']
            quantity = entry.get('quantity', 0.0)
            if kind == 'in':
                unit = last_unit if entry.get('unit_from_previous') else entry['unit_cost']
                moved = unit * quantity
                qty1 = qty0 + quantity
                if qty0 <= 0 or tools.is_zero(qty0, rounding):
                    cost1 = unit
                    value1 = unit * qty1
                else:
                    value1 = value0 + moved
                    cost1 = value1 / qty1 if not tools.is_zero(qty1, rounding) else unit
                signed_qty, signed_value = quantity, moved
            elif kind == 'out':
                unit = entry.get('unit_cost')
                if unit is None:
                    unit = cost0 or entry['product'].with_company(entry['company']).standard_price
                qty1 = qty0 - quantity
                if tools.is_zero(qty1, rounding) and qty0 > 0 and entry.get('unit_cost') is None:
                    moved = value0
                else:
                    moved = unit * quantity
                value1 = value0 - moved
                cost1 = cost0 or unit
                if tools.is_zero(qty1, rounding):
                    value1 = 0.0
                elif qty1 < 0:
                    value1 = cost1 * qty1
                signed_qty, signed_value = -quantity, -moved
            elif kind == 'value':
                moved = entry['value']
                qty1 = qty0
                if qty0 > 0 and not tools.is_zero(qty0, rounding):
                    value1 = value0 + moved
                    cost1 = value1 / qty0
                else:
                    value1, cost1 = value0, cost0
                unit = 0.0
                signed_qty, signed_value = 0.0, moved
            else:  # set the cost
                cost1 = entry['cost']
                qty1 = qty0
                value1 = cost1 * qty0 if qty0 > 0 else (cost1 * qty0 if qty0 < 0 else 0.0)
                unit = cost1
                signed_qty, signed_value = 0.0, value1 - value0
            value1 = currency.round(value1)
            state[key] = [qty1, value1, cost1]
            last_unit = unit
            move = entry.get('move')
            history_values.append({
                'date': entry.get('date') or now,
                'company_id': entry['company'].id,
                'product_id': entry['product'].id,
                'warehouse_id': entry['warehouse'].id or False,
                'position_id': position.id,
                'entry_type': entry['entry_type'],
                'move_id': move.id if move else False,
                'quantity': signed_qty,
                'unit_cost': unit,
                'value': currency.round(signed_value),
                'qty_before': qty0,
                'qty_after': qty1,
                'cost_before': cost0,
                'cost_after': cost1,
                'value_before': value0,
                'value_after': value1,
                'reason': entry.get('reason') or False,
                'reference': entry.get('reference') or (move and (move.picking_id.name or move.reference))
                or False,
                'adjustment_id': entry['adjustment'].id if entry.get('adjustment') else False,
                'landed_cost_id': entry['landed_cost'].id if entry.get('landed_cost') else False,
            })
        for key, (qty, value, cost) in state.items():
            positions[key].sudo().write({'quantity': qty, 'value': value, 'average_cost': cost, 'last_date': now})
        histories = self.env['axwc.history'].sudo().create(history_values)
        self._sync_company_cost({(e['company'], e['product']) for e in entries})
        return histories

    @api.model
    def _sync_company_cost(self, pairs):
        """With warehouse valuation on Odoo 16 to 18, keep the product cost equal to the average of all warehouses.

        Runs at once and again before commit, so that other updates of the cost in the same transaction (for
        example landed costs) cannot leave a different value.
        """
        if not tools.has_layers(self.env):
            return
        pairs = {(c, p) for c, p in pairs if c.axwc_accounting and p.cost_method == 'average'}
        if not pairs:
            return
        self._do_sync_company_cost(pairs)
        pending = self.env.cr.precommit.data.setdefault('axwc.sync', set())
        if not pending:
            self.env.cr.precommit.add(self._precommit_sync)
        pending.update((c.id, p.id) for c, p in pairs)

    def _precommit_sync(self):
        pending = self.env.cr.precommit.data.pop('axwc.sync', set())
        pairs = {(self.env['res.company'].browse(c), self.env['product.product'].browse(p)) for c, p in pending}
        self._do_sync_company_cost({(c, p) for c, p in pairs if p.exists()})

    def _do_sync_company_cost(self, pairs):
        by_company = defaultdict(set)
        for company, product in pairs:
            by_company[company].add(product.id)
        for company, product_ids in by_company.items():
            positions = self.sudo().search([('company_id', '=', company.id), ('product_id', 'in', list(product_ids))])
            totals = defaultdict(lambda: [0.0, 0.0])
            for position in positions:
                if position.quantity > 0:
                    totals[position.product_id.id][0] += position.quantity
                    totals[position.product_id.id][1] += position.value
            for product in self.env['product.product'].browse(list(product_ids)):
                qty, value = totals.get(product.id, (0.0, 0.0))
                if qty > 0 and not tools.is_zero(qty, tools.uom_rounding(product)):
                    cost = value / qty
                    product = product.with_company(company).sudo()
                    if abs(product.standard_price - cost) > 1e-9:
                        product.with_context(disable_auto_svl=True).standard_price = cost


class WarehouseCostHistory(models.Model):
    _name = 'axwc.history'
    _description = 'Warehouse Cost History'
    _order = 'date desc, id desc'

    date = fields.Datetime(required=True, index=True, default=fields.Datetime.now)
    company_id = fields.Many2one('res.company', required=True, index=True)
    currency_id = fields.Many2one(related='company_id.currency_id')
    position_id = fields.Many2one('axwc.position', index=True, ondelete='cascade')
    product_id = fields.Many2one('product.product', required=True, index=True, ondelete='cascade')
    product_tmpl_id = fields.Many2one(related='product_id.product_tmpl_id', store=True)
    categ_id = fields.Many2one(related='product_id.categ_id', store=True, string='Product Category')
    warehouse_id = fields.Many2one('stock.warehouse', index=True, ondelete='cascade')
    entry_type = fields.Selection(ENTRY_TYPES, string='Type', required=True, index=True)
    move_id = fields.Many2one('stock.move', string='Stock Move', index=True, ondelete='set null')
    picking_id = fields.Many2one(related='move_id.picking_id', store=True, string='Transfer')
    quantity = fields.Float(digits='Product Unit of Measure')
    unit_cost = fields.Float()
    value = fields.Monetary('Value Change')
    qty_before = fields.Float('Quantity Before', digits='Product Unit of Measure')
    qty_after = fields.Float('Quantity After', digits='Product Unit of Measure')
    cost_before = fields.Float('Old Cost')
    cost_after = fields.Float('New Cost')
    value_before = fields.Monetary('Value Before')
    value_after = fields.Monetary('Value After')
    cost_change = fields.Float('Cost Change', compute='_compute_cost_change', store=True)
    reason = fields.Char()
    reference = fields.Char('Source')
    user_id = fields.Many2one('res.users', default=lambda self: self.env.user, string='Responsible')
    adjustment_id = fields.Many2one('axwc.adjustment', ondelete='set null')
    landed_cost_id = fields.Many2one('axwc.landed.cost', ondelete='set null')

    @api.depends('cost_before', 'cost_after')
    def _compute_cost_change(self):
        for line in self:
            line.cost_change = line.cost_after - line.cost_before

    @api.model
    def _positions_at(self, company, date, warehouse_ids=None, product_ids=None):
        """``{(product_id, warehouse_id): (quantity, value, cost)}`` at ``date`` from the history."""
        self.flush_model()
        query = """
            SELECT DISTINCT ON (product_id, warehouse_id) product_id, warehouse_id, qty_after, value_after, cost_after
              FROM axwc_history
             WHERE company_id = %s AND date <= %s {extra}
          ORDER BY product_id, warehouse_id, date DESC, id DESC
        """
        params = [company.id, date]
        extra = ''
        if warehouse_ids:
            extra += ' AND warehouse_id IN %s'
            params.append(tuple(warehouse_ids))
        if product_ids:
            extra += ' AND product_id IN %s'
            params.append(tuple(product_ids))
        self.env.cr.execute(query.format(extra=extra), params)
        return {(row[0], row[1] or False): (row[2], row[3], row[4]) for row in self.env.cr.fetchall()}

    def action_open_document(self):
        self.ensure_one()
        target = self.move_id.picking_id or self.adjustment_id or self.landed_cost_id
        if not target:
            return False
        return {
            'type': 'ir.actions.act_window',
            'res_model': target._name,
            'res_id': target.id,
            'view_mode': 'form',
            'views': [(False, 'form')],
            'name': _('Source'),
        }

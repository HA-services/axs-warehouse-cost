from collections import defaultdict

from odoo import models

from . import tools

ORDER = {'in': 0, 'transfer': 1, 'out': 2}


class StockMove(models.Model):
    _inherit = 'stock.move'

    def _action_done(self, cancel_backorder=False):
        res = super()._action_done(cancel_backorder=cancel_backorder)
        moves = res if isinstance(res, models.BaseModel) and res._name == 'stock.move' else self
        moves = moves.filtered(lambda m: m.state == 'done' and m.company_id.axwc_enabled)
        if moves:
            done = self.env['axwc.history'].sudo().search([('move_id', 'in', moves.ids)]).move_id
            (moves - done)._axwc_cost()
        return res

    # ------------------------------------------------------------------ engine

    def _axwc_parts(self):
        """``[(source warehouse, destination warehouse, quantity)]`` of a done move, from its move lines."""
        self.ensure_one()
        product = self.product_id
        quantities = defaultdict(float)
        for line in self.move_line_ids:
            source = tools.warehouse_of(line.location_id)
            destination = tools.warehouse_of(line.location_dest_id)
            internal_source = line.location_id.usage == 'internal'
            internal_destination = line.location_dest_id.usage == 'internal'
            if internal_source and internal_destination and source == destination:
                continue
            quantities[(source.id if internal_source else None, destination.id if internal_destination else None)] \
                += tools.line_quantity(line, product)
        Warehouse = self.env['stock.warehouse']
        parts = []
        for (source, destination), quantity in quantities.items():
            if tools.is_zero(quantity, tools.uom_rounding(product)):
                continue
            parts.append((None if source is None else Warehouse.browse(source),
                          None if destination is None else Warehouse.browse(destination), quantity))
        return parts

    def _axwc_entry_type(self, incoming):
        usage = (self.location_id if incoming else self.location_dest_id).usage
        if usage == 'supplier':
            return 'receipt'
        if usage == 'customer':
            return 'return' if incoming else 'delivery'
        if usage == 'inventory':
            return 'adjustment'
        if usage == 'production':
            return 'production'
        if usage in ('internal', 'transit'):
            return 'transfer_in' if incoming else 'transfer_out'
        return 'other'

    def _axwc_in_unit(self, quantity, warehouse, replay=False):
        """Unit cost of what this move brings into ``warehouse``."""
        self.ensure_one()
        product = self.product_id.with_company(self.company_id)
        if self.location_id.usage == 'inventory' and not self.origin_returned_move_id:
            position = self.env['axwc.position'].sudo().search([
                ('company_id', '=', self.company_id.id), ('product_id', '=', product.id),
                ('warehouse_id', '=', warehouse.id if warehouse else False)], limit=1)
            if position.average_cost:
                return position.average_cost
        if self.location_id.usage == 'transit':
            unit = self._axwc_transit_unit()
            if unit is not None:
                return unit
        if tools.has_layers(self.env):
            layers = self.sudo().stock_valuation_layer_ids.filtered(lambda l: l.quantity > 0)
            layer_qty = sum(layers.mapped('quantity'))
            if layers and not tools.is_zero(layer_qty, tools.uom_rounding(product)):
                return sum(layers.mapped('value')) / layer_qty
        elif 'value' in self._fields and self.value and getattr(self, 'is_in', False):
            valued = sum(tools.line_quantity(l, product) for l in self.move_line_ids
                         if l.location_dest_id.usage == 'internal')
            if valued:
                return self.value / valued
        price = self._get_price_unit()
        if isinstance(price, dict):
            price = next(iter(price.values()), 0.0)
        return price or product.standard_price

    def _axwc_transit_unit(self):
        """Cost of goods arriving from transit: the cost they left their warehouse with."""
        origins, seen = self.move_orig_ids, self.browse()
        for _depth in range(5):
            if not origins:
                break
            history = self.env['axwc.history'].sudo().search([
                ('move_id', 'in', origins.ids), ('entry_type', '=', 'transfer_out')])
            if history:
                qty = -sum(history.mapped('quantity'))
                return -sum(history.mapped('value')) / qty if qty else None
            seen |= origins
            origins = origins.move_orig_ids - seen
        return None

    def _axwc_out_unit(self, replay=False):
        """Cost of an outgoing move: from its valuation layer when stock is valued at warehouse cost."""
        if replay or not tools.has_layers(self.env) or not self.company_id.axwc_accounting:
            return None
        layers = self.sudo().stock_valuation_layer_ids.filtered(lambda l: l.quantity < 0)
        qty = -sum(layers.mapped('quantity'))
        if layers and not tools.is_zero(qty, tools.uom_rounding(self.product_id)):
            return -sum(layers.mapped('value')) / qty
        return None

    def _axwc_cost(self, replay=False):
        """Record the effect of done moves on warehouse costs (receipts first, then transfers, then deliveries)."""
        plans = []
        for move in self:
            if not tools.is_storable(move.product_id) or not move.company_id.axwc_enabled:
                continue
            for source, destination, quantity in move._axwc_parts():
                kind = 'transfer' if source is not None and destination is not None else (
                    'in' if destination is not None else 'out')
                plans.append((ORDER[kind], move.date, move.id, move, source, destination, quantity))
        plans.sort(key=lambda p: (p[0], p[1], p[2]))
        entries = []
        for _order, _date, _id, move, source, destination, quantity in plans:
            common = {'company': move.company_id, 'product': move.product_id, 'quantity': quantity, 'move': move,
                      'date': move.date}
            if source is not None:
                entries.append(dict(common, warehouse=source, kind='out', unit_cost=move._axwc_out_unit(replay),
                                    entry_type=move._axwc_entry_type(False)))
            if destination is not None:
                entry = dict(common, warehouse=destination, kind='in', entry_type=move._axwc_entry_type(True))
                if source is not None:
                    entry['unit_from_previous'] = True
                else:
                    entry['unit_cost'] = move._axwc_in_unit(quantity, destination, replay)
                entries.append(entry)
        if entries:
            self.env['axwc.position']._apply(entries)

    def _create_out_svl(self, forced_quantity=None):
        """Value outgoing moves at the average cost of the warehouse they leave (Odoo 16 to 18)."""
        costs = self._axwc_warehouse_out_costs()
        layers = self.env['stock.valuation.layer']
        plain = self.filtered(lambda m: m.id not in costs)
        by_cost = {}
        for move in self - plain:
            by_cost.setdefault(costs[move.id], self.browse())
            by_cost[costs[move.id]] |= move
        for cost, moves in by_cost.items():
            layers |= super(StockMove, moves.with_context(axwc_out_cost=cost))._create_out_svl(forced_quantity)
        if plain:
            layers |= super(StockMove, plain)._create_out_svl(forced_quantity)
        return layers

    def _axwc_warehouse_out_costs(self):
        """``{move id: warehouse average cost}`` for outgoing moves valued at warehouse cost."""
        wanted = {}
        for move in self:
            company = move.company_id
            if not (company.axwc_enabled and company.axwc_accounting):
                continue
            if move.product_id.with_company(company).cost_method != 'average':
                continue
            warehouses = {tools.warehouse_of(line.location_id) for line in move.move_line_ids
                          if line.location_id.usage == 'internal'}
            if len(warehouses) == 1:
                wanted[move.id] = (company.id, move.product_id.id, warehouses.pop().id or False)
        if not wanted:
            return {}
        positions = self.env['axwc.position'].sudo()._get_positions(set(wanted.values()))
        return {move_id: positions[key].average_cost for move_id, key in wanted.items()
                if positions[key].average_cost}

    def _get_price_unit(self):
        """Stock found by an inventory adjustment comes in at the cost of its warehouse (Odoo 16 to 18)."""
        price = super()._get_price_unit()
        company = self.company_id
        if company.axwc_enabled and company.axwc_accounting and self.location_id.usage == 'inventory' \
                and not self.origin_returned_move_id and len(self.location_dest_id.warehouse_id) == 1:
            position = self.env['axwc.position'].sudo().search([
                ('company_id', '=', company.id), ('product_id', '=', self.product_id.id),
                ('warehouse_id', '=', self.location_dest_id.warehouse_id.id)], limit=1)
            if position.average_cost:
                if isinstance(price, dict):
                    return {lot: position.average_cost for lot in price} or {self.env['stock.lot']: position.average_cost}
                return position.average_cost
        return price

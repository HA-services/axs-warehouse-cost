import base64
import io
import time
import unittest

from odoo import Command, fields
from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase

from odoo.addons.axs_warehouse_cost.models import tools


@tagged('post_install', '-at_install', 'axs_warehouse_cost')
class CostCase(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        env = cls.env
        cls.company = env.company
        cls.company.write({'axwc_enabled': True, 'axwc_accounting': True})
        cls.wh1 = env['stock.warehouse'].search([('company_id', '=', cls.company.id)], limit=1)
        cls.wh2 = env['stock.warehouse'].create({'name': 'East Depot', 'code': 'EAST', 'company_id': cls.company.id})
        cls.customer_loc = env.ref('stock.stock_location_customers')
        cls.supplier_loc = env.ref('stock.stock_location_suppliers')
        cls.inventory_loc = env['stock.location'].search([('usage', '=', 'inventory'), ('company_id', 'in', (cls.company.id, False))], limit=1)
        cls.category = env['product.category'].create({'name': 'Average Goods', 'property_cost_method': 'average'})
        cls.product = env['product.product'].create(dict(
            tools.storable_values(env), name='Steel Bracket', default_code='BRK-01', categ_id=cls.category.id,
            standard_price=0.0))
        cls.vendor = env['res.partner'].create({'name': 'Forge Supplies'})
        cls.customer = env['res.partner'].create({'name': 'Northwind Builders'})
        cls.uom_field = 'uom_id' if 'uom_id' in env['stock.move']._fields else 'product_uom'
        cls.admin = env.ref('base.user_admin')

    # ------------------------------------------------------------------ helpers

    def buy(self, warehouse, qty, price, product=None):
        product = product or self.product
        order = self.env['purchase.order'].create({
            'partner_id': self.vendor.id,
            'picking_type_id': warehouse.in_type_id.id,
            'order_line': [Command.create({'product_id': product.id, 'product_qty': qty, 'price_unit': price})],
        })
        order.button_confirm()
        self.done(order.picking_ids)
        return order

    def done(self, pickings):
        for move in pickings.move_ids:
            self.set_done_qty(move, move.product_uom_qty)
        pickings._action_done()

    def set_done_qty(self, move, qty):
        if 'quantity_done' in move._fields:
            if not move.move_line_ids:
                move._action_assign()
            if move.move_line_ids:
                move.move_line_ids[0].qty_done = qty
                (move.move_line_ids - move.move_line_ids[0]).unlink()
            else:
                move.quantity_done = qty
        else:
            move.quantity = qty
            move.picked = True

    def move(self, source, destination, qty, product=None, **extra):
        product = product or self.product
        values = dict({
            'product_id': product.id, 'product_uom_qty': qty,
            self.uom_field: product.uom_id.id, 'location_id': source.id, 'location_dest_id': destination.id,
            'company_id': self.company.id,
        }, **extra)
        if 'name' in self.env['stock.move']._fields:
            values['name'] = product.name
        move = self.env['stock.move'].create(values)
        move._action_confirm()
        move._action_assign()
        self.set_done_qty(move, qty)
        move._action_done()
        return move

    def position(self, warehouse, product=None):
        return self.env['axwc.position'].search([
            ('company_id', '=', self.company.id), ('product_id', '=', (product or self.product).id),
            ('warehouse_id', '=', warehouse.id)])

    def std(self, product=None):
        return (product or self.product).with_company(self.company).standard_price


class TestCosting(CostCase):

    def test_receipts_per_warehouse(self):
        self.buy(self.wh1, 10, 10.0)
        self.buy(self.wh2, 10, 14.0)
        p1, p2 = self.position(self.wh1), self.position(self.wh2)
        self.assertEqual((p1.quantity, p1.average_cost, p1.value), (10, 10.0, 100.0))
        self.assertEqual((p2.quantity, p2.average_cost, p2.value), (10, 14.0, 140.0))
        self.buy(self.wh1, 10, 20.0)
        self.assertAlmostEqual(self.position(self.wh1).average_cost, 15.0)
        history = self.env['axwc.history'].search([('product_id', '=', self.product.id)], order='id')
        self.assertEqual(history.mapped('entry_type'), ['receipt'] * 3)
        last = history[-1]
        self.assertEqual((last.cost_before, last.cost_after, last.qty_before, last.qty_after), (10.0, 15.0, 10, 20))
        self.assertEqual(last.picking_id.picking_type_id, self.wh1.in_type_id)
        if tools.has_layers(self.env):
            # product cost is the average of the warehouses: (300 + 140) / 30
            self.assertAlmostEqual(self.std(), 440.0 / 30, places=2)

    def test_delivery_at_warehouse_cost(self):
        self.buy(self.wh1, 10, 10.0)
        self.buy(self.wh2, 10, 14.0)
        out = self.move(self.wh2.lot_stock_id, self.customer_loc, 4)
        p2 = self.position(self.wh2)
        self.assertEqual((p2.quantity, p2.average_cost, p2.value), (6, 14.0, 84.0))
        line = self.env['axwc.history'].search([('move_id', '=', out.id)])
        self.assertEqual((line.entry_type, line.quantity, line.value), ('delivery', -4, -56.0))
        self.assertEqual(self.position(self.wh1).quantity, 10)
        if tools.has_layers(self.env):
            layer = out.stock_valuation_layer_ids
            self.assertEqual((layer.unit_cost, layer.value), (14.0, -56.0), 'Valued at the East Depot cost')
            self.assertAlmostEqual(self.std(), 184.0 / 16, places=2)
            self.assertAlmostEqual(self.product.with_company(self.company).value_svl, 184.0)

    def test_transfer_between_warehouses(self):
        self.buy(self.wh1, 10, 20.0)
        self.buy(self.wh2, 10, 10.0)
        transfer = self.move(self.wh1.lot_stock_id, self.wh2.lot_stock_id, 5)
        p1, p2 = self.position(self.wh1), self.position(self.wh2)
        self.assertEqual((p1.quantity, p1.average_cost, p1.value), (5, 20.0, 100.0))
        self.assertEqual((p2.quantity, p2.value), (15, 200.0))
        self.assertAlmostEqual(p2.average_cost, 200.0 / 15)
        types = self.env['axwc.history'].search([('move_id', '=', transfer.id)]).mapped('entry_type')
        self.assertEqual(sorted(types), ['transfer_in', 'transfer_out'])
        self.assertAlmostEqual(p1.value + p2.value, 300.0, msg='Transfers keep the total value')
        internal = self.move(self.wh2.lot_stock_id, self.env['stock.location'].create({
            'name': 'Shelf B', 'location_id': self.wh2.lot_stock_id.id, 'usage': 'internal'}), 3)
        self.assertFalse(self.env['axwc.history'].search([('move_id', '=', internal.id)]),
                         'Moves inside a warehouse do not change its cost')

    def test_transit_carries_the_cost(self):
        self.buy(self.wh1, 10, 30.0)
        self.buy(self.wh2, 10, 10.0)
        transit = self.env['stock.location'].create({'name': 'Truck', 'usage': 'transit',
                                                     'company_id': self.company.id})
        leave = self.move(self.wh1.lot_stock_id, transit, 4)
        self.move(transit, self.wh2.lot_stock_id, 4, move_orig_ids=[Command.set(leave.ids)])
        self.assertEqual(self.position(self.wh1).quantity, 6)
        p2 = self.position(self.wh2)
        self.assertAlmostEqual(p2.average_cost, (100.0 + 120.0) / 14)

    def test_inventory_adjustments_and_scrap(self):
        self.buy(self.wh2, 10, 12.0)
        self.move(self.inventory_loc, self.wh2.lot_stock_id, 2)
        p2 = self.position(self.wh2)
        self.assertEqual((p2.quantity, p2.average_cost), (12, 12.0), 'Found stock comes in at the warehouse cost')
        self.move(self.wh2.lot_stock_id, self.inventory_loc, 3)
        self.assertEqual((self.position(self.wh2).quantity, self.position(self.wh2).value), (9, 108.0))
        entry = self.env['axwc.history'].search([('product_id', '=', self.product.id)], order='id desc', limit=1)
        self.assertEqual(entry.entry_type, 'adjustment')

    def test_customer_return(self):
        self.buy(self.wh1, 10, 10.0)
        out = self.move(self.wh1.lot_stock_id, self.customer_loc, 4)
        self.buy(self.wh1, 4, 22.0)
        self.move(self.customer_loc, self.wh1.lot_stock_id, 1, origin_returned_move_id=out.id)
        entry = self.env['axwc.history'].search([('product_id', '=', self.product.id)], order='id desc', limit=1)
        self.assertEqual(entry.entry_type, 'return')
        self.assertEqual(self.position(self.wh1).quantity, 11)

    def test_negative_stock(self):
        self.buy(self.wh1, 2, 10.0)
        self.move(self.wh1.lot_stock_id, self.customer_loc, 3)
        p1 = self.position(self.wh1)
        self.assertEqual((p1.quantity, p1.average_cost, p1.value), (-1, 10.0, -10.0))
        self.buy(self.wh1, 5, 16.0)
        p1 = self.position(self.wh1)
        self.assertEqual((p1.quantity, p1.average_cost, p1.value), (4, 16.0, 64.0))

    def test_disabled_company(self):
        self.company.axwc_enabled = False
        self.buy(self.wh1, 5, 10.0)
        self.assertFalse(self.position(self.wh1))

    def test_purchase_warehouse_field(self):
        order = self.env['purchase.order'].create({'partner_id': self.vendor.id})
        order.axwc_warehouse_id = self.wh2
        self.assertEqual(order.picking_type_id, self.wh2.in_type_id)
        order.write({'order_line': [Command.create({'product_id': self.product.id, 'product_qty': 3,
                                                    'price_unit': 9.0})]})
        self.assertEqual(order.order_line.axwc_warehouse_id, self.wh2)
        order.button_confirm()
        self.done(order.picking_ids)
        self.assertEqual(self.position(self.wh2).average_cost, 9.0)

    def test_product_tab_and_company_cost(self):
        self.buy(self.wh1, 10, 10.0)
        self.buy(self.wh2, 10, 30.0)
        template = self.product.product_tmpl_id
        self.assertEqual(template.axwc_position_count, 2)
        self.assertTrue(template.axwc_enabled)
        self.assertEqual(set(template.axwc_position_ids.mapped('warehouse_id.code')), {self.wh1.code, 'EAST'})
        p2 = self.position(self.wh2)
        if tools.has_layers(self.env):
            self.assertAlmostEqual(p2.company_cost, 20.0)
            self.assertAlmostEqual(p2.difference_percent, 50.0)
        self.assertEqual(template.action_axwc_view_costs()['res_model'], 'axwc.position')


class TestAdjustmentsAndCosts(CostCase):

    def test_cost_adjustment_with_approval(self):
        self.buy(self.wh2, 10, 10.0)
        self.company.axwc_approval = True
        user = self.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Stock Clerk', 'login': 'clerk', 'email': 'clerk@example.com',
            ('group_ids' if 'group_ids' in self.env['res.users']._fields else 'groups_id'):
                [Command.set([self.env.ref('stock.group_stock_user').id])]})
        adjustment = self.env['axwc.adjustment'].with_user(user).create({
            'reason': 'Supplier credit note', 'line_ids': [Command.create({
                'product_id': self.product.id, 'warehouse_id': self.wh2.id, 'new_cost': 8.0})]})
        self.assertTrue(adjustment.name.startswith('WCA/'))
        self.assertEqual(adjustment.line_ids.current_cost, 10.0)
        self.assertAlmostEqual(adjustment.value_change, -20.0)
        # A manager who only works in another company is not asked, and the clerk cannot read that company.
        groups = 'group_ids' if 'group_ids' in self.env['res.users']._fields else 'groups_id'
        other = self.env['res.company'].create({'name': 'Other Branch'})
        outsider = self.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Branch Manager', 'login': 'branch', 'email': 'branch@example.com',
            'company_id': other.id, 'company_ids': [Command.set([other.id])],
            groups: [Command.set([self.env.ref('stock.group_stock_manager').id])]})
        self.env.invalidate_all()
        adjustment.with_user(user).action_submit()
        self.assertEqual(adjustment.state, 'to_approve')
        self.assertTrue(adjustment.activity_ids)
        self.assertIn(self.admin, adjustment.activity_ids.user_id)
        self.assertNotIn(outsider, adjustment.activity_ids.user_id)
        self.assertEqual(self.position(self.wh2).average_cost, 10.0)
        with self.assertRaises(UserError):
            adjustment.with_user(user).action_approve()
        adjustment.with_user(self.admin).action_approve()
        self.assertEqual(adjustment.state, 'done')
        self.assertFalse(adjustment.activity_ids)
        p2 = self.position(self.wh2)
        self.assertEqual((p2.average_cost, p2.value), (8.0, 80.0))
        entry = adjustment.history_ids
        self.assertEqual((entry.entry_type, entry.cost_before, entry.cost_after, entry.value), ('manual', 10.0, 8.0, -20.0))
        if tools.has_layers(self.env):
            self.assertAlmostEqual(self.product.with_company(self.company).value_svl, 80.0)
            self.assertAlmostEqual(self.std(), 8.0)
        with self.assertRaises(UserError):
            adjustment.unlink()

    def test_adjustment_without_approval_and_reject(self):
        self.buy(self.wh1, 5, 10.0)
        adjustment = self.env['axwc.adjustment'].create({
            'reason': 'Count correction', 'line_ids': [Command.create({
                'product_id': self.product.id, 'warehouse_id': self.wh1.id, 'new_cost': 11.0})]})
        adjustment.action_submit()
        self.assertEqual(adjustment.state, 'done')
        self.assertEqual(self.position(self.wh1).average_cost, 11.0)
        self.company.axwc_approval = True
        other = self.env['axwc.adjustment'].create({'reason': 'Try', 'line_ids': [Command.create({
            'product_id': self.product.id, 'warehouse_id': self.wh1.id, 'new_cost': 12.0})]})
        other.state = 'to_approve'
        other.with_user(self.admin).action_reject()
        self.assertEqual(other.state, 'rejected')
        other.action_draft()
        self.assertEqual(other.state, 'draft')
        with self.assertRaises(UserError):
            self.env['axwc.adjustment'].create({'reason': 'Empty'}).action_submit()

    def test_transfer_landed_cost(self):
        self.buy(self.wh1, 10, 20.0)
        transfer = self.move(self.wh1.lot_stock_id, self.wh2.lot_stock_id, 4)
        other = self.env['product.product'].create(dict(tools.storable_values(self.env), name='Bolt', categ_id=self.category.id))
        self.buy(self.wh1, 6, 5.0, product=other)
        transfer2 = self.move(self.wh1.lot_stock_id, self.wh2.lot_stock_id, 6, product=other)
        picking = self.env['stock.picking'].create({
            'picking_type_id': self.wh1.int_type_id.id, 'location_id': self.wh1.lot_stock_id.id,
            'location_dest_id': self.wh2.lot_stock_id.id})
        (transfer | transfer2).write({'picking_id': picking.id})
        cost = self.env['axwc.landed.cost'].create({
            'picking_ids': [Command.set(picking.ids)],
            'cost_line_ids': [Command.create({'name': 'Freight', 'amount': 50.0, 'split_method': 'quantity'})],
        })
        cost.action_compute()
        self.assertEqual(sorted(cost.split_line_ids.mapped('additional_cost')), [20.0, 30.0])
        cost.action_validate()
        self.assertEqual(cost.state, 'done')
        p2 = self.position(self.wh2)
        self.assertEqual((p2.quantity, p2.value), (4, 100.0))
        self.assertEqual(p2.average_cost, 25.0)
        self.assertEqual(self.position(self.wh2, other).value, 60.0)
        self.assertEqual(self.position(self.wh1).average_cost, 20.0, 'The sending warehouse keeps its cost')
        if tools.has_layers(self.env):
            self.assertAlmostEqual(self.product.with_company(self.company).value_svl, 220.0)
        with self.assertRaises(UserError):
            cost.unlink()
        empty = self.env['axwc.landed.cost'].create({
            'picking_ids': [Command.set(self.env['purchase.order'].search([], limit=1).picking_ids.ids)],
            'cost_line_ids': [Command.create({'name': 'Freight', 'amount': 5.0})]})
        with self.assertRaises(UserError):
            empty.action_compute()

    def test_revaluation_by_warehouse(self):
        if not tools.has_layers(self.env):
            raise unittest.SkipTest('The revaluation wizard exists on Odoo 16 to 18')
        self.buy(self.wh1, 10, 10.0)
        self.buy(self.wh2, 10, 10.0)
        wizard = self.env['stock.valuation.layer.revaluation'].with_context(
            default_product_id=self.product.id, default_company_id=self.company.id).create({
                'added_value': 50.0, 'reason': 'Duty', 'axwc_warehouse_id': self.wh2.id})
        wizard.action_validate_revaluation()
        self.assertEqual(self.position(self.wh2).average_cost, 15.0)
        self.assertEqual(self.position(self.wh1).average_cost, 10.0)
        self.assertAlmostEqual(self.std(), 12.5)

    def test_journal_entries(self):
        if not tools.has_layers(self.env):
            raise unittest.SkipTest('Accounting integration exists on Odoo 16 to 18')
        Account = self.env['account.account']
        company_field = {'company_id': self.company.id} if 'company_id' in Account._fields else {}

        def account(code, kind):
            return Account.create(dict({'name': code, 'code': code, 'account_type': kind}, **company_field))

        valuation, stock_in, stock_out, adjust = (account('WC1001', 'asset_current'), account('WC2001', 'liability_current'),
                                                  account('WC5001', 'expense'), account('WC5002', 'expense'))
        journal = self.env['account.journal'].create({'name': 'Stock WC', 'code': 'WCSJ', 'type': 'general',
                                                      'company_id': self.company.id})
        self.category.write({
            'property_valuation': 'real_time', 'property_stock_valuation_account_id': valuation.id,
            'property_stock_account_input_categ_id': stock_in.id, 'property_stock_account_output_categ_id': stock_out.id,
            'property_stock_journal': journal.id})
        self.company.axwc_adjust_account_id = adjust
        self.buy(self.wh1, 10, 10.0)
        self.buy(self.wh2, 10, 14.0)
        out = self.move(self.wh2.lot_stock_id, self.customer_loc, 5)
        entry = out.stock_valuation_layer_ids.account_move_id
        self.assertEqual(entry.line_ids.filtered(lambda l: l.account_id == valuation).credit, 70.0)
        adjustment = self.env['axwc.adjustment'].create({'reason': 'Correction', 'line_ids': [Command.create({
            'product_id': self.product.id, 'warehouse_id': self.wh1.id, 'new_cost': 12.0})]})
        adjustment.action_submit()
        lines = self.env['account.move.line'].search([('account_id', '=', adjust.id)])
        self.assertEqual(sum(lines.mapped('credit')), 20.0)
        balance = sum(self.env['account.move.line'].search([('account_id', '=', valuation.id)]).mapped('balance'))
        self.assertAlmostEqual(balance, self.product.with_company(self.company).value_svl)
        self.assertAlmostEqual(balance, sum(self.env['axwc.position'].search([
            ('product_id', '=', self.product.id)]).mapped('value')))


class TestReports(CostCase):

    def test_history_at_date_and_valuation_wizard(self):
        self.buy(self.wh1, 10, 10.0)
        self.buy(self.wh2, 10, 14.0)
        self.env['axwc.history'].search([]).write({'date': fields.Datetime.to_datetime('2026-01-10 10:00:00')})
        self.buy(self.wh1, 10, 20.0)
        before = self.env['axwc.history']._positions_at(self.company, fields.Datetime.to_datetime('2026-02-01'))
        self.assertEqual(before[(self.product.id, self.wh1.id)], (10.0, 100.0, 10.0))
        wizard = self.env['axwc.valuation.wizard'].create({'date': fields.Datetime.to_datetime('2026-02-01')})
        rows = wizard._rows()
        self.assertEqual(len(rows), 2)
        now = self.env['axwc.valuation.wizard'].create({'warehouse_ids': [Command.set(self.wh1.ids)]})
        self.assertEqual([(r[2], r[3], r[4]) for r in now._rows()], [(20.0, 300.0, 15.0)])
        action = now.action_view()
        self.assertEqual(len(now.line_ids), 1)
        self.assertEqual(action['res_model'], 'axwc.valuation.line')
        summary = self.env['axwc.valuation.wizard'].create({'report_type': 'summary'})
        self.assertEqual(sum(v[2] for _w, v in summary._summary(summary._rows())), 440.0)
        comparison = self.env['axwc.valuation.wizard'].create({'report_type': 'comparison'})
        warehouses, products = comparison._comparison(comparison._rows())
        self.assertEqual(len(warehouses), 2)
        self.assertEqual(products[0][1][self.wh2][2], 14.0)
        for kind in ('detailed', 'summary', 'comparison'):
            report = self.env['axwc.valuation.wizard'].create({'report_type': kind})
            self.assertTrue(report.action_excel()['url'].startswith('/web/content/'))
            self.assertTrue(report.excel_file)
            html = self.env['ir.actions.report']._render_qweb_html(
                'axs_warehouse_cost.action_report_valuation', report.ids)[0].decode()
            self.assertIn('Stock Valuation by Warehouse', html)
            self.assertIn('East Depot', html)

    def test_export_and_import_costs(self):
        self.buy(self.wh1, 10, 10.0)
        self.buy(self.wh2, 10, 14.0)
        tool = self.env['axwc.cost.io'].create({})
        tool.action_export()
        rows = tools.read_xlsx(tools.binary_bytes(tool.export_file))
        self.assertEqual(rows[0][:2], ['Internal Reference', 'Product'])
        self.assertIn('EAST', rows[0])
        east = rows[0].index('EAST')
        self.assertEqual(rows[1][0], 'BRK-01')
        self.assertEqual(rows[1][east], 14.0)
        import xlsxwriter
        output = io.BytesIO()
        book = xlsxwriter.Workbook(output, {'in_memory': True})
        sheet = book.add_worksheet()
        for r, row in enumerate(rows):
            for c, value in enumerate(row):
                sheet.write(r, c, value)
        sheet.write(1, east, 13.5)
        book.close()
        importer = self.env['axwc.cost.io'].create({'file': base64.b64encode(output.getvalue()).decode(),
                                                    'filename': 'costs.xlsx', 'reason': 'Price list 2026'})
        action = importer.action_import()
        adjustment = self.env['axwc.adjustment'].browse(action['res_id'])
        self.assertEqual(len(adjustment.line_ids), 1, 'Only changed costs are imported')
        self.assertEqual((adjustment.line_ids.warehouse_id, adjustment.line_ids.new_cost), (self.wh2, 13.5))
        csv_text = 'Internal Reference;Product;EAST\nBRK-01;Steel Bracket;12,25\n'
        importer = self.env['axwc.cost.io'].create({'file': base64.b64encode(csv_text.encode()).decode(),
                                                    'filename': 'costs.csv'})
        adjustment = self.env['axwc.adjustment'].browse(importer.action_import()['res_id'])
        self.assertEqual(adjustment.line_ids.new_cost, 12.25)
        bad = self.env['axwc.cost.io'].create({'file': base64.b64encode(b'Code;Product;NOPE\nX;Y;1\n').decode(),
                                               'filename': 'bad.csv'})
        with self.assertRaises(UserError):
            bad.action_import()
        missing = self.env['axwc.cost.io'].create({
            'file': base64.b64encode(b'Internal Reference;Product;EAST\nZZZ;Unknown;1\n').decode(), 'filename': 'm.csv'})
        with self.assertRaises(UserError):
            missing.action_import()

    def test_rebuild(self):
        self.buy(self.wh1, 10, 10.0)
        self.buy(self.wh2, 10, 20.0)
        self.move(self.wh2.lot_stock_id, self.customer_loc, 5)
        positions_before = {(p.warehouse_id.id, p.quantity, round(p.value, 2)) for p in
                            self.env['axwc.position'].search([('product_id', '=', self.product.id)])}
        wizard = self.env['axwc.rebuild.wizard'].with_user(self.admin).create(
            {'mode': 'history', 'product_ids': [Command.set(self.product.ids)]})
        self.assertEqual(wizard.action_rebuild()['tag'], 'display_notification')
        positions_after = {(p.warehouse_id.id, p.quantity, round(p.value, 2)) for p in
                           self.env['axwc.position'].search([('product_id', '=', self.product.id)])}
        self.assertEqual(positions_before, positions_after)
        self.env['axwc.rebuild.wizard'].with_user(self.admin).create({'mode': 'stock'}).action_rebuild()
        p1, p2 = self.position(self.wh1), self.position(self.wh2)
        self.assertEqual((p1.quantity, p2.quantity), (10, 5))
        self.assertEqual(set(self.env['axwc.history'].search([('product_id', '=', self.product.id)]).mapped('entry_type')),
                         {'opening'})
        if tools.has_layers(self.env):
            self.assertAlmostEqual(p1.value + p2.value, self.product.with_company(self.company).value_svl, places=2)


class TestAccess(CostCase):

    def test_rights(self):
        self.buy(self.wh1, 5, 10.0)
        Users = self.env['res.users'].with_context(no_reset_password=True)
        field = 'group_ids' if 'group_ids' in Users._fields else 'groups_id'
        clerk = Users.create({'name': 'Clerk', 'login': 'clerk2', field: [Command.set([self.env.ref('stock.group_stock_user').id])]})
        sales = Users.create({'name': 'Seller', 'login': 'seller', field: [Command.set([self.env.ref('base.group_user').id])]})
        self.assertTrue(clerk.has_group('axs_warehouse_cost.group_axwc_user'))
        self.assertFalse(clerk.has_group('axs_warehouse_cost.group_axwc_manager'))
        self.assertTrue(self.admin.has_group('axs_warehouse_cost.group_axwc_manager'))
        self.assertEqual(len(self.env['axwc.position'].with_user(clerk).search([('product_id', '=', self.product.id)])), 1)
        with self.assertRaises(AccessError):
            self.env['axwc.position'].with_user(clerk).search([], limit=1).write({'average_cost': 1})
        with self.assertRaises(AccessError):
            self.env['axwc.position'].with_user(sales).search([])
        with self.assertRaises(UserError):
            self.env['axwc.rebuild.wizard'].with_user(clerk).create({}).action_rebuild()
        with self.assertRaises(AccessError):
            self.env['axwc.landed.cost'].with_user(clerk).create({})
        other_company = self.env['res.company'].create({'name': 'Other Co'})
        self.env['axwc.position'].create({'company_id': other_company.id, 'product_id': self.product.id})
        self.assertFalse(self.env['axwc.position'].with_user(clerk).search([('company_id', '=', other_company.id)]))

    def test_settings(self):
        settings = self.env['res.config.settings'].create({'axwc_enabled': True, 'axwc_approval': True})
        settings.execute()
        self.assertTrue(self.company.axwc_approval)
        self.assertEqual(settings.axwc_layers, tools.has_layers(self.env))


class TestScale(CostCase):

    def test_many_moves(self):
        products = self.env['product.product'].create([dict(
            tools.storable_values(self.env), name='Part %s' % i, categ_id=self.category.id) for i in range(20)])
        order = self.env['purchase.order'].create({
            'partner_id': self.vendor.id, 'picking_type_id': self.wh1.in_type_id.id,
            'order_line': [Command.create({'product_id': p.id, 'product_qty': 50, 'price_unit': 5.0 + i})
                           for i, p in enumerate(products)]})
        order.button_confirm()
        start = time.time()
        self.done(order.picking_ids)
        self.assertEqual(len(self.env['axwc.position'].search([('product_id', 'in', products.ids)])), 20)
        picking = self.env['stock.picking'].create({
            'picking_type_id': self.wh1.out_type_id.id, 'location_id': self.wh1.lot_stock_id.id,
            'location_dest_id': self.customer_loc.id, 'partner_id': self.customer.id,
            'move_ids': [Command.create(dict({'name': p.name} if 'name' in self.env['stock.move']._fields else {}, **{
                                         'product_id': p.id, 'product_uom_qty': 10,
                                         self.uom_field: p.uom_id.id, 'location_id': self.wh1.lot_stock_id.id,
                                         'location_dest_id': self.customer_loc.id})) for p in products]})
        picking.action_confirm()
        picking.action_assign()
        self.done(picking)
        positions = self.env['axwc.position'].search([('product_id', 'in', products.ids)])
        self.assertEqual(set(positions.mapped('quantity')), {40.0})
        self.assertLess(time.time() - start, 60)

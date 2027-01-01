import base64
import csv
import io

from odoo import _, api, fields, models
from odoo.exceptions import UserError

from ..models import tools


class RebuildWizard(models.TransientModel):
    _name = 'axwc.rebuild.wizard'
    _description = 'Rebuild Warehouse Costs'

    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    mode = fields.Selection([
        ('stock', 'Start from the current stock'),
        ('history', 'Replay the stock move history'),
    ], default='stock', required=True,
        help='Current stock: every warehouse starts with its quantity at the current product cost, so warehouse '
             'values add up to the stock valuation. History: done moves are replayed by date to find the cost each '
             'warehouse had.')
    product_ids = fields.Many2many('product.product', string='Products', help='Leave empty for all products.')

    def action_rebuild(self):
        self.ensure_one()
        if not self.env.user.has_group('axs_warehouse_cost.group_axwc_manager'):
            raise UserError(_('Only warehouse costing managers can rebuild costs.'))
        company = self.company_id
        if not company.axwc_enabled:
            raise UserError(_('Turn on Warehouse Costing for %s first.', company.name))
        domain = [('company_id', '=', company.id)]
        if self.product_ids:
            domain.append(('product_id', 'in', self.product_ids.ids))
        self.env['axwc.history'].sudo().search(domain).unlink()
        self.env['axwc.position'].sudo().search(domain).unlink()
        if self.mode == 'stock':
            count = self._rebuild_from_stock()
        else:
            count = self._rebuild_from_history()
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Warehouse costs rebuilt'),
                'message': _('%s cost records created.', count),
                'type': 'success',
                'next': self.env['ir.actions.act_window']._for_xml_id('axs_warehouse_cost.action_axwc_position'),
            },
        }

    def _rebuild_from_stock(self):
        company = self.company_id
        domain = [('company_id', '=', company.id), ('location_id.usage', '=', 'internal')]
        if self.product_ids:
            domain.append(('product_id', 'in', self.product_ids.ids))
        quantities = {}
        for quant in self.env['stock.quant'].sudo().search(domain):
            if not tools.is_storable(quant.product_id):
                continue
            key = (quant.product_id, quant.location_id.warehouse_id)
            quantities[key] = quantities.get(key, 0.0) + quant.quantity
        totals = {}
        for (product, _warehouse), qty in quantities.items():
            totals[product] = totals.get(product, 0.0) + qty
        entries = []
        for (product, warehouse), qty in quantities.items():
            if tools.is_zero(qty, tools.uom_rounding(product)):
                continue
            product_c = product.with_company(company)
            cost = product_c.standard_price
            if tools.has_layers(self.env) and totals[product] > 0:
                value_svl = product_c.value_svl
                if product_c.quantity_svl and not tools.is_zero(product_c.quantity_svl, tools.uom_rounding(product)):
                    cost = value_svl / product_c.quantity_svl
            entries.append({
                'company': company, 'product': product, 'warehouse': warehouse, 'kind': 'in' if qty > 0 else 'out',
                'quantity': abs(qty), 'unit_cost': cost, 'entry_type': 'opening', 'reference': _('Opening balance'),
            })
        self.env['axwc.position']._apply(entries)
        return len(entries)

    def _rebuild_from_history(self):
        company = self.company_id
        domain = [('company_id', '=', company.id), ('state', '=', 'done')]
        if self.product_ids:
            domain.append(('product_id', 'in', self.product_ids.ids))
        moves = self.env['stock.move'].sudo().search(domain, order='date, id')
        count = 0
        for start in range(0, len(moves), 500):
            batch = moves[start:start + 500]
            for move in batch:
                move._axwc_cost(replay=True)
            count += len(batch)
        return count


class ValuationWizard(models.TransientModel):
    _name = 'axwc.valuation.wizard'
    _description = 'Warehouse Stock Valuation'

    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    currency_id = fields.Many2one(related='company_id.currency_id')
    date = fields.Datetime('At Date', required=True, default=fields.Datetime.now)
    report_type = fields.Selection([
        ('summary', 'Summary by warehouse'),
        ('detailed', 'Detailed by product'),
        ('comparison', 'Warehouse comparison'),
    ], default='detailed', required=True)
    warehouse_ids = fields.Many2many('stock.warehouse', string='Warehouses',
                                     domain="[('company_id', '=', company_id)]")
    categ_ids = fields.Many2many('product.category', string='Product Categories')
    product_ids = fields.Many2many('product.product', string='Products')
    include_empty = fields.Boolean('Include Products Without Stock')
    line_ids = fields.One2many('axwc.valuation.line', 'wizard_id')
    excel_file = fields.Binary(readonly=True, attachment=False)
    excel_name = fields.Char()

    def _rows(self):
        """``[(product, warehouse, quantity, value, cost)]`` at the date, filtered."""
        self.ensure_one()
        products = self.product_ids
        if self.categ_ids:
            products |= self.env['product.product'].search([('categ_id', 'child_of', self.categ_ids.ids)])
        data = self.env['axwc.history']._positions_at(
            self.company_id, self.date, self.warehouse_ids.ids or None, products.ids or None)
        Product = self.env['product.product']
        Warehouse = self.env['stock.warehouse']
        rows = []
        for (product_id, warehouse_id), (qty, value, cost) in data.items():
            if not self.include_empty and tools.is_zero(qty or 0.0):
                continue
            rows.append((Product.browse(product_id), Warehouse.browse(warehouse_id) if warehouse_id else Warehouse,
                         qty or 0.0, value or 0.0, cost or 0.0))
        rows.sort(key=lambda r: (r[1].name or '', r[0].display_name or ''))
        return rows

    def _comparison(self, rows):
        warehouses = sorted({r[1] for r in rows}, key=lambda w: w.name or '')
        products = {}
        for product, warehouse, qty, value, cost in rows:
            products.setdefault(product, {})[warehouse] = (qty, value, cost)
        return warehouses, sorted(products.items(), key=lambda item: item[0].display_name)

    def _summary(self, rows):
        totals = {}
        for product, warehouse, qty, value, _cost in rows:
            entry = totals.setdefault(warehouse, [0, 0.0, 0.0])
            entry[0] += 1
            entry[1] += qty
            entry[2] += value
        return sorted(totals.items(), key=lambda item: item[0].name or '')

    def action_view(self):
        self.ensure_one()
        rows = self._rows()
        self.line_ids = [(5, 0, 0)] + [(0, 0, {
            'product_id': product.id, 'warehouse_id': warehouse.id, 'quantity': qty, 'value': value, 'cost': cost,
        }) for product, warehouse, qty, value, cost in rows]
        view_type = 'pivot' if self.report_type == 'comparison' else 'list'
        action = self.env['ir.actions.act_window']._for_xml_id('axs_warehouse_cost.action_axwc_valuation_line')
        action['domain'] = [('wizard_id', '=', self.id)]
        action['name'] = _('Stock Valuation at %s', fields.Datetime.to_string(self.date))
        if self.report_type == 'summary':
            action['context'] = {'search_default_group_warehouse': 1}
        if view_type == 'pivot':
            views = [v for v in action.get('views', []) if v[1] == 'pivot'] + \
                [v for v in action.get('views', []) if v[1] != 'pivot']
            action['views'] = views
        return action

    def action_pdf(self):
        self.ensure_one()
        return self.env.ref('axs_warehouse_cost.action_report_valuation').report_action(self, config=False)

    def action_excel(self):
        self.ensure_one()
        import xlsxwriter
        rows = self._rows()
        output = io.BytesIO()
        book = xlsxwriter.Workbook(output, {'in_memory': True})
        sheet = book.add_worksheet(_('Valuation'))
        bold = book.add_format({'bold': True, 'bg_color': '#E8EEF4', 'border': 1})
        money = book.add_format({'num_format': '#,##0.00'})
        qty_format = book.add_format({'num_format': '#,##0.00'})
        title = book.add_format({'bold': True, 'font_size': 14})
        sheet.write(0, 0, _('Warehouse Stock Valuation'), title)
        sheet.write(1, 0, '%s, %s' % (self.company_id.name, fields.Datetime.to_string(self.date)))
        row = 3
        if self.report_type == 'summary':
            headers = [_('Warehouse'), _('Products'), _('Quantity'), _('Value')]
            for col, header in enumerate(headers):
                sheet.write(row, col, header, bold)
            for warehouse, (count, qty, value) in self._summary(rows):
                row += 1
                sheet.write(row, 0, warehouse.name or _('Other locations'))
                sheet.write(row, 1, count)
                sheet.write(row, 2, qty, qty_format)
                sheet.write(row, 3, value, money)
        elif self.report_type == 'comparison':
            warehouses, products = self._comparison(rows)
            headers = [_('Reference'), _('Product')] + [w.name or _('Other locations') for w in warehouses]
            for col, header in enumerate(headers):
                sheet.write(row, col, header, bold)
            for product, cells in products:
                row += 1
                sheet.write(row, 0, product.default_code or '')
                sheet.write(row, 1, product.name)
                for col, warehouse in enumerate(warehouses, start=2):
                    if warehouse in cells:
                        sheet.write(row, col, cells[warehouse][2], money)
        else:
            headers = [_('Warehouse'), _('Reference'), _('Product'), _('Category'), _('Quantity'), _('Unit'),
                       _('Average Cost'), _('Value')]
            for col, header in enumerate(headers):
                sheet.write(row, col, header, bold)
            for product, warehouse, qty, value, cost in rows:
                row += 1
                sheet.write(row, 0, warehouse.name or _('Other locations'))
                sheet.write(row, 1, product.default_code or '')
                sheet.write(row, 2, product.name)
                sheet.write(row, 3, product.categ_id.display_name or '')
                sheet.write(row, 4, qty, qty_format)
                sheet.write(row, 5, product.uom_id.name)
                sheet.write(row, 6, cost, money)
                sheet.write(row, 7, value, money)
        sheet.set_column(0, 1, 18)
        sheet.set_column(2, 3, 30)
        sheet.set_column(4, 10, 14)
        book.close()
        self.write({'excel_file': base64.b64encode(output.getvalue()).decode(),
                    'excel_name': 'warehouse_valuation_%s.xlsx' % fields.Date.to_string(self.date)})
        return {
            'type': 'ir.actions.act_url',
            'url': '/web/content/axwc.valuation.wizard/%s/excel_file/%s?download=true' % (self.id, self.excel_name),
            'target': 'self',
        }


class ValuationLine(models.TransientModel):
    _name = 'axwc.valuation.line'
    _description = 'Warehouse Stock Valuation Line'
    _order = 'warehouse_id, product_id'

    wizard_id = fields.Many2one('axwc.valuation.wizard', required=True, ondelete='cascade')
    currency_id = fields.Many2one(related='wizard_id.currency_id')
    product_id = fields.Many2one('product.product', readonly=True)
    categ_id = fields.Many2one(related='product_id.categ_id', string='Product Category')
    uom_id = fields.Many2one(related='product_id.uom_id', string='Unit')
    warehouse_id = fields.Many2one('stock.warehouse', readonly=True)
    quantity = fields.Float(digits='Product Unit of Measure', readonly=True)
    cost = fields.Float('Average Cost', readonly=True, group_operator='avg')
    value = fields.Monetary(readonly=True)


class CostImportExport(models.TransientModel):
    _name = 'axwc.cost.io'
    _description = 'Import or Export Warehouse Costs'

    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    categ_ids = fields.Many2many('product.category', string='Product Categories',
                                 help='Leave empty to export every product with a warehouse cost.')
    file = fields.Binary('File', attachment=False)
    filename = fields.Char()
    reason = fields.Char(default=lambda self: _('Imported costs'))
    export_file = fields.Binary(readonly=True, attachment=False)
    export_name = fields.Char()

    def _warehouses(self):
        return self.env['stock.warehouse'].search([('company_id', '=', self.company_id.id)], order='sequence, id')

    def action_export(self):
        self.ensure_one()
        import xlsxwriter
        warehouses = self._warehouses()
        domain = [('company_id', '=', self.company_id.id)]
        if self.categ_ids:
            domain.append(('product_id.categ_id', 'child_of', self.categ_ids.ids))
        positions = self.env['axwc.position'].search(domain)
        products = positions.product_id.sorted('display_name')
        index = {(p.product_id.id, p.warehouse_id.id): p.average_cost for p in positions}
        output = io.BytesIO()
        book = xlsxwriter.Workbook(output, {'in_memory': True})
        sheet = book.add_worksheet(_('Costs'))
        bold = book.add_format({'bold': True, 'bg_color': '#E8EEF4', 'border': 1})
        price = book.add_format({'num_format': '0.0000'})
        headers = ['Internal Reference', 'Product'] + [w.code for w in warehouses]
        for col, header in enumerate(headers):
            sheet.write(0, col, header, bold)
        for row, product in enumerate(products, start=1):
            sheet.write(row, 0, product.default_code or '')
            sheet.write(row, 1, product.display_name)
            for col, warehouse in enumerate(warehouses, start=2):
                if (product.id, warehouse.id) in index:
                    sheet.write(row, col, index[(product.id, warehouse.id)], price)
        sheet.set_column(0, 0, 18)
        sheet.set_column(1, 1, 36)
        sheet.set_column(2, 2 + len(warehouses), 12)
        book.close()
        self.write({'export_file': base64.b64encode(output.getvalue()).decode(), 'export_name': 'warehouse_costs.xlsx'})
        return {
            'type': 'ir.actions.act_url',
            'url': '/web/content/axwc.cost.io/%s/export_file/warehouse_costs.xlsx?download=true' % self.id,
            'target': 'self',
        }

    def _read_rows(self):
        if not self.file:
            raise UserError(_('Choose the file to import.'))
        content = tools.binary_bytes(self.file)
        name = (self.filename or '').lower()
        if name.endswith('.csv'):
            text = content.decode('utf-8-sig')
            try:
                dialect = csv.Sniffer().sniff(text[:2048], delimiters=',;\t')
            except csv.Error:
                dialect = csv.excel
            return [row for row in csv.reader(io.StringIO(text), dialect)]
        if name.endswith('.xlsx'):
            try:
                return tools.read_xlsx(content)
            except Exception as error:
                raise UserError(_('The file could not be read as an XLSX spreadsheet.')) from error
        raise UserError(_('Import a CSV or XLSX file.'))

    def action_import(self):
        self.ensure_one()
        rows = self._read_rows()
        if len(rows) < 2:
            raise UserError(_('The file has no rows to import.'))
        header = [str(h).strip() for h in rows[0]]
        if len(header) < 3 or header[1].lower() != 'product':
            raise UserError(_('The first row must be: Internal Reference, Product, then one warehouse code per '
                              'column. Export the costs to get the layout.'))
        warehouses = {w.code: w for w in self._warehouses()}
        unknown = [code for code in header[2:] if code and code not in warehouses]
        if unknown:
            raise UserError(_('Unknown warehouse codes: %s.', ', '.join(unknown)))
        Product = self.env['product.product']
        positions = self.env['axwc.position'].search([('company_id', '=', self.company_id.id)])
        index = {(p.product_id.id, p.warehouse_id.id): p.average_cost for p in positions}
        lines, errors = [], []
        for number, row in enumerate(rows[1:], start=2):
            row = list(row) + [''] * (len(header) - len(row))
            code, name = str(row[0] or '').strip(), str(row[1] or '').strip()
            if not code and not name:
                continue
            product = Product.search([('default_code', '=', code)], limit=1) if code else Product
            if not product and name:
                product = Product.search([('name', '=', name)], limit=1)
            if not product:
                errors.append(_('Row %(row)s: product %(product)s not found.', row=number, product=code or name))
                continue
            for col, wh_code in enumerate(header[2:], start=2):
                cell = row[col]
                if cell in ('', None) or not wh_code:
                    continue
                try:
                    cost = float(str(cell).replace(',', '.')) if not isinstance(cell, (int, float)) else float(cell)
                except ValueError:
                    errors.append(_('Row %(row)s: %(value)s is not a cost.', row=number, value=cell))
                    continue
                if cost < 0:
                    errors.append(_('Row %(row)s: a cost cannot be negative.', row=number))
                    continue
                warehouse = warehouses[wh_code]
                current = index.get((product.id, warehouse.id))
                if current is not None and abs(current - cost) < 1e-6:
                    continue
                lines.append((0, 0, {'product_id': product.id, 'warehouse_id': warehouse.id, 'new_cost': cost}))
        if errors:
            raise UserError('\n'.join(errors[:20]))
        if not lines:
            raise UserError(_('No cost in the file differs from the current costs.'))
        adjustment = self.env['axwc.adjustment'].create({
            'company_id': self.company_id.id, 'reason': self.reason or _('Imported costs'), 'line_ids': lines})
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'axwc.adjustment',
            'res_id': adjustment.id,
            'view_mode': 'form',
            'views': [(False, 'form')],
        }

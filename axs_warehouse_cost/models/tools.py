"""Helpers that hide differences between Odoo versions."""
import inspect

from odoo.tools import float_is_zero


def has_layers(env):
    """Odoo 16 to 18 value stock with valuation layers; Odoo 19 and later value stock moves directly."""
    return 'stock.valuation.layer' in env


def is_storable(product):
    if 'is_storable' in product._fields:
        return product.is_storable
    return product.type == 'product'


def storable_values(env):
    if 'is_storable' in env['product.template']._fields:
        return {'type': 'consu', 'is_storable': True}
    return {'type': 'product'}


def warehouse_of(location):
    """Warehouse of an internal location, or False."""
    if location and location.usage == 'internal':
        return location.warehouse_id
    return location.browse()


def line_quantity(line, product):
    """Done quantity of a move line in the product unit."""
    if 'quantity_product_uom' in line._fields:
        return line.quantity_product_uom
    return line.product_uom_id._compute_quantity(line.qty_done, product.uom_id, rounding_method='HALF-UP')


def is_zero(value, rounding=0.0001):
    return float_is_zero(value, precision_rounding=rounding)


def count_by(model, domain, field):
    if 'aggregates' in inspect.signature(type(model)._read_group).parameters:
        return {record.id: count for record, count in model._read_group(domain, [field], ['__count'])}
    return {row[field][0]: row['%s_count' % field] for row in model.read_group(domain, [field], [field]) if row[field]}


def uom_rounding(product):
    """Rounding of the product unit (Odoo 20 uses the decimal precision instead of a rounding per unit)."""
    rounding = getattr(product.uom_id, 'rounding', None)
    if rounding:
        return rounding
    digits = product.env['decimal.precision'].precision_get('Product Unit of Measure')
    return 10 ** -digits


def read_xlsx(content):
    """Rows of the first sheet of an XLSX file, without third-party libraries."""
    import re
    import zipfile
    from xml.etree import ElementTree

    ns = {'s': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
    with zipfile.ZipFile(io_bytes(content)) as archive:
        shared = []
        if 'xl/sharedStrings.xml' in archive.namelist():
            root = ElementTree.fromstring(archive.read('xl/sharedStrings.xml'))
            for item in root.findall('s:si', ns):
                shared.append(''.join(t.text or '' for t in item.iter('{%s}t' % ns['s'])))
        sheets = sorted(n for n in archive.namelist() if re.match(r'xl/worksheets/sheet\d+\.xml$', n))
        if not sheets:
            return []
        root = ElementTree.fromstring(archive.read(sheets[0]))
    rows = []
    for row in root.iter('{%s}row' % ns['s']):
        values = {}
        for cell in row.findall('s:c', ns):
            ref = cell.get('r', '')
            letters = ''.join(ch for ch in ref if ch.isalpha())
            col = 0
            for ch in letters:
                col = col * 26 + (ord(ch.upper()) - 64)
            kind = cell.get('t')
            node = cell.find('s:v', ns)
            if kind == 'inlineStr':
                text = ''.join(t.text or '' for t in cell.iter('{%s}t' % ns['s']))
            elif node is None:
                text = ''
            elif kind == 's':
                text = shared[int(node.text)]
            elif kind in ('str', 'b', 'e'):
                text = node.text or ''
            else:
                try:
                    number = float(node.text)
                    text = int(number) if number.is_integer() and 'E' not in node.text and '.' not in node.text \
                        else number
                except (TypeError, ValueError):
                    text = node.text or ''
            values[col - 1] = text
        if values:
            rows.append([values.get(i, '') for i in range(max(values) + 1)])
    return rows


def io_bytes(content):
    import io
    return io.BytesIO(content)


def binary_bytes(value):
    """Raw bytes of a binary field value (base64 up to Odoo 19, a binary value object on Odoo 20)."""
    import base64
    if not value:
        return b''
    content = getattr(value, 'content', None)
    if content is not None:
        return content() if callable(content) else content
    return base64.b64decode(value)

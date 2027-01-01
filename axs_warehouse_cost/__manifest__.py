{
    'name': 'AXSync Warehouse Average Costing',
    'version': '17.0.1.0.0',
    'summary': 'Average cost per product and warehouse, warehouse valuation, cost history, adjustments with '
               'approval, transfer landed costs and Excel cost import',
    'description': 'Warehouse-wise average costing for Odoo: an average cost per product in every warehouse, '
                   'valuation at a date per warehouse, cost change history, cost adjustments with approval, landed '
                   'costs on transfers between warehouses and bulk cost import and export.',
    'category': 'Inventory/Inventory',
    'author': 'AXSync',
    'website': 'https://axsync.com',
    'support': 'hunain@axsync.com',
    'license': 'OPL-1',
    'price': 110.0,
    'currency': 'USD',
    'depends': ['stock_account', 'purchase_stock'],
    'data': [
        'security/security.xml',
        'security/ir.model.access.csv',
        'data/data.xml',
        'report/report.xml',
        'views/position_views.xml',
        'views/adjustment_views.xml',
        'views/wizard_views.xml',
        'views/other_views.xml',
        'views/settings_views.xml',
        'views/revaluation_views.xml',
        'views/menus.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'axs_warehouse_cost/static/src/scss/costing.scss',
        ],
    },
    'images': ['static/description/banner.png'],
    'installable': True,
    'application': False,
}

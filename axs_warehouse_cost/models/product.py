from odoo import api, fields, models


class ProductTemplate(models.Model):
    _inherit = 'product.template'

    axwc_position_ids = fields.One2many('axwc.position', compute='_compute_axwc_positions',
                                        string='Warehouse Costs')
    axwc_enabled = fields.Boolean(compute='_compute_axwc_positions')
    axwc_position_count = fields.Integer(compute='_compute_axwc_positions')

    @api.depends_context('company')
    def _compute_axwc_positions(self):
        company = self.env.company
        positions = self.env['axwc.position'].search([
            ('company_id', '=', company.id), ('product_tmpl_id', 'in', self.ids)])
        for template in self:
            mine = positions.filtered(lambda p: p.product_tmpl_id == template)
            template.axwc_position_ids = mine
            template.axwc_position_count = len(mine)
            template.axwc_enabled = company.axwc_enabled

    def action_axwc_view_costs(self):
        action = self.env['ir.actions.act_window']._for_xml_id('axs_warehouse_cost.action_axwc_position')
        action['domain'] = [('product_tmpl_id', 'in', self.ids)]
        action['context'] = {'search_default_group_product': 0}
        return action


class ProductProduct(models.Model):
    _inherit = 'product.product'

    axwc_position_ids = fields.One2many('axwc.position', 'product_id', string='Warehouse Costs')

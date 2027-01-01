from odoo import api, fields, models

from . import tools


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    axwc_enabled = fields.Boolean(related='company_id.axwc_enabled', readonly=False)
    axwc_accounting = fields.Boolean(related='company_id.axwc_accounting', readonly=False)
    axwc_approval = fields.Boolean(related='company_id.axwc_approval', readonly=False)
    axwc_adjust_account_id = fields.Many2one(related='company_id.axwc_adjust_account_id', readonly=False)
    axwc_layers = fields.Boolean(compute='_compute_axwc_layers')

    @api.depends('company_id')
    def _compute_axwc_layers(self):
        for settings in self:
            settings.axwc_layers = tools.has_layers(self.env)

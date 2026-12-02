# -*- coding: utf-8 -*-
from odoo import models


class AccountMove(models.Model):
    _inherit = 'account.move'

    def write(self, vals):
        if not self.env.context.get('allow_cleaner_change_wizard'):
            return super(AccountMove, self).write(vals)

        line_cmds = vals.get('line_ids')
        if not line_cmds:
            return super(AccountMove, self).write(vals)

        pure_analytic = True
        for cmd in line_cmds:
            if not isinstance(cmd, (list, tuple)) or len(cmd) < 3:
                pure_analytic = False
                break

            cmd_type, _, cmd_vals = cmd[0], cmd[1], cmd[2] or {}

            if cmd_type != 1:
                pure_analytic = False
                break

            allowed_keys = {
                'analytic_distribution',
                'analytic_distribution_search',
                'analytic_distribution_is_fully_linked',
            }
            if set(cmd_vals.keys()) - allowed_keys:
                pure_analytic = False
                break

        if not pure_analytic:
            return super(AccountMove, self).write(vals)

        reconciled_ids_per_move = {}
        for move in self:
            rec_lines = move.line_ids.filtered('reconciled')
            if rec_lines:
                reconciled_ids_per_move[move.id] = rec_lines.ids
                rec_lines.remove_move_reconcile()

        try:
            with self.env.cr.savepoint():
                res = super(AccountMove, self).write(vals)
        except Exception:
            for move in self:
                ids = reconciled_ids_per_move.get(move.id) or []
                if ids:
                    lines = self.env['account.move.line'].browse(ids).exists()
                    if lines:
                        lines.reconcile()
            raise

        for move in self:
            ids = reconciled_ids_per_move.get(move.id) or []
            if ids:
                lines = move.line_ids.filtered(lambda l: l.id in ids)
                if lines:
                    lines.reconcile()

        return res


class AccountMoveLine(models.Model):
    _inherit = 'account.move.line'

    def _inverse_analytic_distribution(self):
        if not self.env.context.get('allow_cleaner_change_wizard'):
            return super()._inverse_analytic_distribution()

        posted_lines = self.filtered(lambda l: l.parent_state == 'posted')
        other_lines = self - posted_lines

        if other_lines:
            super(AccountMoveLine, other_lines)._inverse_analytic_distribution()

        if posted_lines:
            posted_lines.analytic_line_ids.unlink()
            posted_lines._create_analytic_lines()

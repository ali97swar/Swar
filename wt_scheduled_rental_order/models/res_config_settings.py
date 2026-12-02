# -*- coding: utf-8 -*-
from odoo import api, fields, models
from ast import literal_eval


class ResConfigSettings(models.TransientModel):
	_inherit = 'res.config.settings'

	rental_delivery_default_product_id = fields.Many2one('product.product', string="Delivery Product", readonly=False ,domain="[('type', '=', 'service')]")
	rental_tool_default_product_id = fields.Many2one('product.product', string="Tool Product", readonly=False ,domain="[('type', '=', 'service')]")
	# abc = fields.Char()

	# def set_values(self):
	# 	res = super(ResConfigSettings, self).set_values()
	# 	rental_delivery_default_product_id = self.rental_delivery_default_product_id
	# 	rental_tool_default_product_id = self.rental_delivery_default_product_id
	# 	if rental_delivery_default_product_id :
	# 		self.env['ir.config_parameter'].sudo().set_param("wt_scheduled_rental_order.rental_delivery_default_product_id", rental_delivery_default_product_id.id)
	# 	if rental_tool_default_product_id:
	# 		self.env['ir.config_parameter'].sudo().set_param("wt_scheduled_rental_order.rental_tool_default_product_id", rental_tool_default_product_id.id)
	# 	if not rental_delivery_default_product_id:
	# 		self.env['ir.config_parameter'].sudo().set_param("wt_scheduled_rental_order.rental_delivery_default_product_id", False)
	# 	if not rental_tool_default_product_id:
	# 		self.env['ir.config_parameter'].sudo().set_param("wt_scheduled_rental_order.rental_tool_default_product_id", False)
	# 	return res
	#
	# @api.model
	# def get_values(self):
	# 	res = super(ResConfigSettings, self).get_values()
	# 	params = self.env['ir.config_parameter'].sudo()
	# 	rental_delivery_default_product_id = params.get_param('wt_scheduled_rental_order.rental_delivery_default_product_id')
	# 	rental_tool_default_product_id = params.get_param('wt_scheduled_rental_order.rental_tool_default_product_id')
	# 	print(rental_tool_default_product_id,788888888888888888888)
	# 	if rental_delivery_default_product_id :
	# 		res.update(
	# 			rental_delivery_default_product_id=int(rental_delivery_default_product_id),
	# 		)
	# 	if rental_tool_default_product_id:
	# 		res.update(
	# 			rental_tool_default_product_id=int(rental_tool_default_product_id),
	#
	# 		)
	#
	# 	if not rental_delivery_default_product_id:
	# 		res.update(
	# 			rental_delivery_default_product_id=False,
	# 		)
	# 	if not rental_tool_default_product_id:
	# 		print(99999999999999999999999999)
	#
	# 		res.update(
	# 			rental_tool_default_product_id=False,
	#
	# 		)
	# 	return res

	def set_values(self):
		super(ResConfigSettings, self).set_values()
		params = self.env['ir.config_parameter'].sudo()
		params.set_param('wt_scheduled_rental_order.rental_delivery_default_product_id', repr(self.rental_delivery_default_product_id.id))
		params.set_param('wt_scheduled_rental_order.rental_tool_default_product_id', repr(self.rental_tool_default_product_id.id))

	@api.model
	def get_values(self):
		res = super(ResConfigSettings, self).get_values()
		params = self.env['ir.config_parameter'].sudo()
		res.update(
			rental_delivery_default_product_id=literal_eval(params.get_param('wt_scheduled_rental_order.rental_delivery_default_product_id', 'False')),
			rental_tool_default_product_id=literal_eval(params.get_param('wt_scheduled_rental_order.rental_tool_default_product_id', 'False')),

		)

		return res
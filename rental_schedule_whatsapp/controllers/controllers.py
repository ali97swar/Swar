# -*- coding: utf-8 -*-
# from odoo import http


# class RentalScheduleWhatsapp(http.Controller):
#     @http.route('/rental_schedule_whatsapp/rental_schedule_whatsapp', auth='public')
#     def index(self, **kw):
#         return "Hello, world"

#     @http.route('/rental_schedule_whatsapp/rental_schedule_whatsapp/objects', auth='public')
#     def list(self, **kw):
#         return http.request.render('rental_schedule_whatsapp.listing', {
#             'root': '/rental_schedule_whatsapp/rental_schedule_whatsapp',
#             'objects': http.request.env['rental_schedule_whatsapp.rental_schedule_whatsapp'].search([]),
#         })

#     @http.route('/rental_schedule_whatsapp/rental_schedule_whatsapp/objects/<model("rental_schedule_whatsapp.rental_schedule_whatsapp"):obj>', auth='public')
#     def object(self, obj, **kw):
#         return http.request.render('rental_schedule_whatsapp.object', {
#             'object': obj
#         })


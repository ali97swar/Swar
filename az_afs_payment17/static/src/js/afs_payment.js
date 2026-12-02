//odoo.define('payment_afs.payment_form', function (require) {
//"use strict";
//
//var ajax = require('web.ajax');
//var core = require('web.core');
//var qweb = core.qweb;
//var Dialog = require('web.Dialog');
//var rpc = require('web.rpc');
//var _t = core._t;
//
////ajax.loadXML('/az_afs_payment17/static/src/xml/afs_templates.xml', qweb);
//
//$('#o_payment_form_pay').on('click', function(values){
////	var provider = $('input[type=radio]:checked');
//	var provider = $("input[name='pm_id']:checked") || $('input[type=radio]:checked');
//	var order_id = $('#payment_method').attr('data-order-id')
////	console.log("provider", provider)
////	console.log("provider[0].dataset.provider", provider[0].dataset.provider)
////	console.log("provider[0].dataset.acquirerId", provider[0].dataset.acquirerId)
////	console.log("order_id123", order_id)
//	if (provider[0].dataset.provider == 'afs'){
////	    console.log("provider[0].dataset.provider", provider[0].dataset.provider)
//		ajax.jsonRpc("/get_afs_session_data", 'call', {'acquirer_id':parseInt(provider[0].dataset.acquirerId), 'order_id':order_id}).then(function(data) {
////		    console.log("acquirer_id", parseInt(provider[0].dataset.acquirerId))
//	        function randomId() {
//			    var chars = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ", length = 10;
//			    var result = '';
//			    for (var i = length; i > 0; --i) result += chars[Math.round(Math.random() * (chars.length - 1))];
//			    return result;
//			}
//	       	if (data && provider[0].dataset.provider == 'afs'){
//	       		if (data['result'] != 'ERROR'){
//					Checkout.configure({
//					    session: {
//					    	id: data['session']['id'],
//				        },
//					});
//					Checkout.showPaymentPage()
//				}
//				else{
//					var error_msg = data['error']['explanation']
//					Dialog.alert(self, _t(error_msg),{
//						title: _t('Invalid Request')
//					});
//					return false;
//				}
//			}
//    	})
//    }
//});
//
//});
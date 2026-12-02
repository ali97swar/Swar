/** @odoo-module **/

import { Dialog } from "@web/core/dialog/dialog";
import { patch } from "@web/core/utils/patch";
import { GanttController } from "@web_gantt/gantt_controller";
import { useService } from "@web/core/utils/hooks";
import { _t } from "@web/core/l10n/translation";



patch(GanttController.prototype, {
    setup() {
        super.setup(...arguments);
        this.openBookingWizard = this.openBookingWizard.bind(this);
    },

    openBookingWizard() {
        this.env.services.action.doAction({
            name: _t("Book"),
            type: "ir.actions.act_window",
            res_model: "sale.rental.order.create.wizard",
            view_mode: "form",
            views: [[false, "form"]],
            target: "new",
        },{
            onClose: () => this.model.fetchData(),
        });
    },
});
/** @odoo-module **/

import { _t } from "@web/core/l10n/translation";
import { useService } from "@web/core/utils/hooks";
import { GanttRenderer } from "@web_gantt/gantt_renderer";
import { patch } from "@web/core/utils/patch";
import { serializeDateTime, serializeDate } from "@web/core/l10n/dates";
import { ScheduledRentalOrderGanttPopover } from "@wt_scheduled_rental_order/js/views/gantt/gantt_popover";

patch(GanttRenderer.prototype, {
    /**
     * @returns {string}
     */
    getFormatDayName() {
        var gant_view_size = $('input[id="gant_view_size"]').val() || 100
        var view_size = parseInt(gant_view_size, 10);
        if(view_size > 150){
            return 'cccc'
        }
        return 'ccc'
    },
});

export class ScheduledRentalRenderer extends GanttRenderer {
    static components = {
        ...GanttRenderer.components,
        Popover: ScheduledRentalOrderGanttPopover,
    }
	/**
     * @override
     */
    setup() {
        super.setup();
        this.orm = useService("orm");
    }

    onViewSizeChange(){
        var gant_view_size = $('input[id="gant_view_size"]').val() || 100
        if(document.getElementsByClassName('wt_gant_main_renderer').length){
            document.getElementsByClassName('wt_gant_main_renderer')[0].style.width = gant_view_size.toString()+'%';
        }
        this.model.fetchData()
    }
    // /**
    //  * @returns {string}
    //  */
    // getFormatDayName() {
    //     var gant_view_size = $('input[id="gant_view_size"]').val() || 100
    //     var view_size = parseInt(gant_view_size, 10);
    //     if(view_size > 150){
    //         return 'cccc'
    //     }
    //     return 'ccc'
    // }
    /**
     * @override
     */
//    enrichPill() {
//        const pill = super.enrichPill(...arguments);
//        const { record } = pill;
//        if (record && record.state === 'cancel'){
//            pill.className += ' wt_rental_cancle_order'
//        }
//        return pill;
//    }
    enrichPill() {
        const pill = super.enrichPill(...arguments);
        if (pill?.record?.state === "cancel") {
            pill.el?.classList?.add("wt_rental_cancle_order");
            pill.className = (pill.className || "") + " wt_rental_cancle_order";
        }
        return pill;
    }
    onSelectStop() {
        if(this.model.metaData.resModel == 'sale.rental.schedule'){
            const { canPlan } = this.model.metaData;
            if (this.selection.active) {
                this.selection.active = false;
                const { rowId, initialIndex, lastSelectId } = this.selection;
                const columnStart = Math.min(initialIndex, lastSelectId);
                const columnStop = Math.max(initialIndex, lastSelectId);
                for (const cell of this.getCellsOnRow(rowId)) {
                    cell.classList.remove("o_drag_hover");
                }
                this.onOpenRentalWizard(rowId, columnStart, columnStop);
            }
        }else{
            super.onSelectStop();
        }
    }

//    onOpenRentalWizard(rowId, columnStart, columnStop) {
//        const { start, stop } = this.getColumnStartStop(columnStart, columnStop);
//        const context = this.model.getDialogContext({
//            rowId,
//            start,
//            stop,
//            withDefault: true,
//        });
//        this.env.services.action.doAction({
//            name: _t("Create"),
//            type: "ir.actions.act_window",
//            res_model: "sale.rental.order.create.wizard",
//            view_mode: "form",
//            views: [[false, "form"]],
//            target: "new",
//            context: {
//                'default_product_ids': [context.default_product_id],
//                'default_date_start': context.default_pickup_date,
//                'default_date_end': context.default_return_date,
//                'default_quantity': 1,
//            },
//        },{
//            onClose: () => this.model.fetchData(),
//        });
//    }

    async onOpenRentalWizard(rowId, columnStart, columnStop) {
        const { start, stop } = this.getColumnStartStop(columnStart, columnStop);
        const context = this.model.getDialogContext({
            rowId,
            start,
            stop,
            withDefault: true,
        });

        let defaultProductId = context.default_product_id;

        if (!defaultProductId && context.default_cleaner_id) {
            const cleanerId = context.default_cleaner_id;

            const products = await this.orm.searchRead(
                "product.product",
                [["product_tmpl_id.employee_id", "=", cleanerId]],
                ["id"],
                { limit: 1, load: false }
            );

            if (products.length) {
                defaultProductId = products[0].id;
            }
        }

        const actionContext = {
            default_date_start: context.default_pickup_date,
            default_date_end: context.default_return_date,
            default_quantity: 1,
        };
        if (defaultProductId) {
            actionContext.default_product_ids = [defaultProductId];
        }

        this.env.services.action.doAction(
            {
                name: _t("Create"),
                type: "ir.actions.act_window",
                res_model: "sale.rental.order.create.wizard",
                view_mode: "form",
                views: [[false, "form"]],
                target: "new",
                context: actionContext,
            },
            {
                onClose: () => this.model.fetchData(),
            }
        );
    }

    /**
     * @override
     */
    getPopoverProps(pill) {
        const { record } = pill;
        const displayName = record.display_name;
        const { canEdit, dateStartField, dateStopField } = this.model.metaData;
        const context = this.popoverTemplate
            ? { ...record }
            : /* Default context */ {
                  name: displayName,
                  start: record[dateStartField].toFormat("f"),
                  stop: record[dateStopField].toFormat("f"),
              };
        return {
            title: displayName,
            context,
            template: this.popoverTemplate,
            onClickViewRental: () => this.openRentalWizardRecord(record.id),
            button: {
                text: _t("Edit"),
                onClick: () => this.openRentalRecord(record.id)
            },
        };
    }
    async openRentalRecord(record_id){
        const rental_schedule = await this.orm.searchRead(
            'sale.rental.schedule',
            [['id','=',record_id]],
            ['id', 'name','order_id'],
            { limit: 1, load: false }
        );
        if(rental_schedule.length && rental_schedule[0].order_id){
            this.actionService.doAction({
                name: "Rental Order",
                type: 'ir.actions.act_window',
                res_model: 'sale.order',
                views: [[false, 'form']],
                res_id: rental_schedule[0].order_id,
            },{
                onClose: () => this.model.fetchData(),
            });
        }else{
            this.model.mutex.exec(
                () => this.props.openDialog({ resId: record_id }) // (canEdit is also considered in openDialog)
            )
        }
    }
    async openRentalWizardRecord(record_id){
        const rental_schedule = await this.orm.searchRead(
            'sale.rental.schedule',
            [['id','=',record_id]],
            ['id', 'name','order_id'],
            { limit: 1, load: false }
        );
        if(rental_schedule.length && rental_schedule[0].order_id){
            this.env.services.action.doAction({
                name: _t(rental_schedule[0].name),
                type: "ir.actions.act_window",
                res_model: "sale.rental.order.create.wizard",
                view_mode: "form",
                views: [[false, "form"]],
                target: "new",
                context: {
                    'default_order_id': rental_schedule[0].order_id,
                },
            },{
                onClose: () => this.model.fetchData(),
            });
        }else{
            this.model.mutex.exec(
                () => this.props.openDialog({ resId: record_id }) // (canEdit is also considered in openDialog)
            )
        }
    }
}
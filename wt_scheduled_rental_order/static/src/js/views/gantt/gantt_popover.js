/** @odoo-module **/

import { GanttPopover } from "@web_gantt/gantt_popover";

export class ScheduledRentalOrderGanttPopover extends GanttPopover {
    static template = "wt_scheduled_rental_order.GanttPopover";
    static props = [
        ...GanttPopover.props,
        'onClickViewRental',
    ];

    onClickViewRental() {
        this.props.onClickViewRental();
        this.props.close();
    }
}
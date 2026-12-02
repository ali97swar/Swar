/** @odoo-module **/

import { registry } from "@web/core/registry";
import { ScheduledRentalRenderer } from "@wt_scheduled_rental_order/js/views/gantt/gantt_renderer";
import { ganttView } from "@web_gantt/gantt_view";

export const ScheduledRentalGanttView = {
    ...ganttView,
    Renderer: ScheduledRentalRenderer,
};

registry.category("views").add("scheduled_rental_order_gantt", ScheduledRentalGanttView);
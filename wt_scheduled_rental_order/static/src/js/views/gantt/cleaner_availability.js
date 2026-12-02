/** @odoo-module **/

import { GanttRenderer } from "@web_gantt/gantt_renderer";
import { patch } from "@web/core/utils/patch";
import { serializeDate } from "@web/core/l10n/dates";

patch(GanttRenderer.prototype, {
    async onClickCleanerAvailability() {
        if (!this.model || this.model.metaData.resModel !== "sale.rental.schedule") {
            return;
        }

        const focusDate = this.model.metaData.focusDate;
        const dateStr = serializeDate(focusDate);

        const action = await this.env.services.orm.call(
            "sale.rental.schedule",
            "action_open_cleaner_availability_wizard",
            [],
            { date: dateStr }
        );

        this.env.services.action.doAction(action);
    },
});
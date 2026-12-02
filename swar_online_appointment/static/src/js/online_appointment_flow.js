/** @odoo-module **/

import publicWidget from "@web/legacy/js/public/public_widget";
import { jsonrpc } from "@web/core/network/rpc_service";
import { _t } from "@web/core/l10n/translation";

publicWidget.registry.SwarOnlineAppointment = publicWidget.Widget.extend({
    selector: "#swar-online-appointment",

    events: {
        "change input[name='date']": "_onInputsChanged",
        "change select[name='duration_hours']": "_onInputsChanged",
        "change input[name='day_part']": "_onInputsChanged",
        "change input[name='visit_type']": "_onVisitTypeChanged",
        "change select[name='repeat_unit']": "_onRepeatUnitChanged",
        "change select[name='repeat_type']": "_onRepeatTypeChanged",
        "click .swar-slot-chip": "_onSlotClicked",
        "click #swar-next-step": "_onNextClicked",
    },

    init() {
        this._super.apply(this, arguments);
        this._debug = false;
    },

    async start() {
        await this._super(...arguments);
        this._debug = String(this.el?.dataset?.debug || "") === "1";
        this._log("SwarOnlineAppointment started");

        this._toggleRecurringBlock();
        this._updateRecurrenceUI();
        await this._refreshSlots();
        this._updateNextButtonState();
    },

    // --------------------------------------------------
    // Helpers
    // --------------------------------------------------
    _log(...args) {
        if (this._debug) {
            console.log("[Swar Online Appt]", ...args);
        }
    },

    _getPayload() {
        const dateInput = this.el.querySelector("input[name='date']");
        const durSelect = this.el.querySelector("select[name='duration_hours']");
        const dayPartInput = this.el.querySelector("input[name='day_part']:checked");

        const date = dateInput ? dateInput.value : "";
        const duration_hours = durSelect ? durSelect.value : "4";
        const day_part = dayPartInput ? dayPartInput.value : "am";

        return { date, duration_hours, day_part };
    },

    _getCsrfToken() {
        const input = this.el.querySelector("input[name='csrf_token']");
        if (input && input.value) {
            return input.value;
        }
        return (window.odoo && window.odoo.csrf_token) || "";
    },

    _getSelectedTime() {
        const hidden = this.el.querySelector("input[name='selected_time']");
        return hidden ? hidden.value : "";
    },

    _setSelectedTime(value) {
        const hidden = this.el.querySelector("input[name='selected_time']");
        if (hidden) {
            hidden.value = value || "";
        }
        this._updateNextButtonState();
    },

    _updateNextButtonState() {
        const nextBtn = this.el.querySelector("#swar-next-step");
        if (!nextBtn) {
            return;
        }
        const hasSelection = !!this._getSelectedTime();
        nextBtn.disabled = !hasSelection;
    },

    _isFriday(dateStr) {
        if (!dateStr) return false;
        const d = new Date(dateStr + 'T00:00:00');
        return d.getDay() === 5; // 5 = Friday
    },

    _filterPastSlots(payload, slots) {
        // Hide slots in the past IF the selected date is today
        const date = payload.date;
        if (!date) {
            return slots;
        }

        const now = new Date();
        const yyyy = now.getFullYear();
        const mm = String(now.getMonth() + 1).padStart(2, "0");
        const dd = String(now.getDate()).padStart(2, "0");
        const todayStr = `${yyyy}-${mm}-${dd}`;

        if (date !== todayStr) {
            return slots;
        }

        const nowMinutes = now.getHours() * 60 + now.getMinutes();

        return slots.filter((s) => {
            const v = s.value || "00:00";
            const parts = v.split(":");
            const h = parseInt(parts[0] || "0", 10);
            const m = parseInt(parts[1] || "0", 10);
            const minutes = h * 60 + m;
            return minutes >= nowMinutes;
        });
    },

    async _refreshSlots() {
        const wrap = this.el.querySelector("#swar-slots-wrap");
        if (!wrap) {
            return;
        }

        // when filters change, clear selected slot
        this._setSelectedTime("");

        const payload = this._getPayload();
        this._log("Refreshing slots with", payload);

        // Friday is a public holiday ? show warning and stop
        if (this._isFriday(payload.date)) {
            wrap.innerHTML = `
                <div class="alert alert-warning mb-0 mt-2 py-2">
                    <i class="fa fa-calendar-times-o me-1"></i>
                    ${_t("Friday is a public holiday. No Cleaners are available. Please select a different day.")}
                </div>
            `;
            return;
        }

        try {
            let res = await jsonrpc("/online-appointment/slots", payload);
            let slots = Array.isArray(res?.slots) ? res.slots : [];

            // Hide past slots when date is today
            slots = this._filterPastSlots(payload, slots);

            if (slots.length) {
                const html = `
                    <div class="d-flex flex-wrap gap-2">
                        ${slots
                            .map(
                                (s) => `
                            <button type="button"
                                    class="swar-slot-chip"
                                    data-time="${s.value}">
                                ${s.label || ""}
                            </button>
                        `
                            )
                            .join("")}
                    </div>
                `;
                wrap.innerHTML = html;
            } else {
                wrap.innerHTML = `
                    <div class="alert alert-warning mb-0 mt-2 py-2">
                        ${_t("No valid slots for this date, duration and shift.\n Please adjust your selection or check configuration.")}
                    </div>
                `;
            }
        } catch (e) {
            console.error("Failed to load slots", e);
            wrap.innerHTML = `
                <div class="alert alert-danger mb-0 mt-2 py-2">
                    ${_t("Could not load slots. Please try again.")}
                </div>
            `;
        }
    },

    _toggleRecurringBlock() {
        const visitTypeInput = this.el.querySelector("input[name='visit_type']:checked");
        const isRecurring = visitTypeInput && visitTypeInput.value === "recurring";
        const block = this.el.querySelector(".swar-recurring-block");
        if (block) {
            if (isRecurring) {
                block.classList.remove("d-none");
            } else {
                block.classList.add("d-none");
            }
        }
    },

    _updateRecurrenceUI() {
        const unitSelect = this.el.querySelector("select[name='repeat_unit']");
        const typeSelect = this.el.querySelector("select[name='repeat_type']");

        const unit = unitSelect ? unitSelect.value : "week";
        const type = typeSelect ? typeSelect.value : "forever";

        const weekdaysBlock = this.el.querySelector("#repeat-weekdays-block");
        const intervalWrap = this.el.querySelector("#repeat-interval-wrap");
        const untilWrap = this.el.querySelector("#repeat-until-wrap");
        const numberWrap = this.el.querySelector("#repeat-number-wrap");

        // repeat_unit logic: week_day => show "Repeat on days", hide simple interval
        if (weekdaysBlock && intervalWrap) {
            if (unit === "week_day") {
                weekdaysBlock.classList.remove("d-none");
                intervalWrap.classList.add("d-none");
            } else {
                weekdaysBlock.classList.add("d-none");
                intervalWrap.classList.remove("d-none");
            }
        }

        // repeat_type logic: until/x_times/forever
        if (untilWrap && numberWrap) {
            if (type === "until") {
                untilWrap.classList.remove("d-none");
                numberWrap.classList.add("d-none");
            } else if (type === "x_times") {
                untilWrap.classList.add("d-none");
                numberWrap.classList.remove("d-none");
            } else {
                // forever
                untilWrap.classList.add("d-none");
                numberWrap.classList.add("d-none");
            }
        }
    },

    // --------------------------------------------------
    // Handlers
    // --------------------------------------------------
    _onInputsChanged() {
        this._refreshSlots();
    },

    _onVisitTypeChanged() {
        this._toggleRecurringBlock();
        this._updateRecurrenceUI();
    },

    _onRepeatUnitChanged() {
        this._updateRecurrenceUI();
    },

    _onRepeatTypeChanged() {
        this._updateRecurrenceUI();
    },

    _collectStep1Data() {
        const dateInput = this.el.querySelector("input[name='date']");
        const durationSelect = this.el.querySelector("select[name='duration_hours']");
        const dayPart = this.el.querySelector("input[name='day_part']:checked");
        const visitType = this.el.querySelector("input[name='visit_type']:checked");

        const repeatUnit = this.el.querySelector("select[name='repeat_unit']");
        const repeatType = this.el.querySelector("select[name='repeat_type']");
        const repeatInterval = this.el.querySelector("input[name='repeat_interval']");
        const repeatUntil = this.el.querySelector("input[name='repeat_until']");
        const repeatNumber = this.el.querySelector("input[name='repeat_number']");

        const weekDayInputs = this.el.querySelectorAll("input[name='repeat_interval_day_ids']:checked");
        const weekDayIds = [...weekDayInputs].map((el) => el.value);

        const selectedTime = this._getSelectedTime();

        return {
            csrf_token: this._getCsrfToken(),
            date: dateInput ? dateInput.value : null,
            duration_hours: durationSelect ? durationSelect.value : "1",
            day_part: dayPart ? dayPart.value : "am",
            visit_type: visitType ? visitType.value : "single",
            selected_time: selectedTime,
            repeat_unit: repeatUnit ? repeatUnit.value : null,
            repeat_type: repeatType ? repeatType.value : "forever",
            repeat_interval: repeatInterval ? repeatInterval.value : "1",
            repeat_until: repeatUntil ? repeatUntil.value : null,
            repeat_number: repeatNumber ? repeatNumber.value : "0",
            repeat_interval_day_ids: weekDayIds,
        };
    },

    async _onNextClicked(ev) {
        ev.preventDefault();

        const selectedTime = this._getSelectedTime();
        if (!selectedTime) {
            return; // no slot selected
        }

        const payload = this._collectStep1Data();
        const res = await jsonrpc("/online-appointment/step1/save", payload);
        if (res && res.ok === false && res.error) {
            alert(res.error);
            return;
        }
        window.location = (res && res.next_url) || "/online-appointment/cleaners";
    },

    _onSlotClicked(ev) {
        const btn = ev.currentTarget;
        const time = btn.dataset.time || "";

        // visual selection
        const all = this.el.querySelectorAll(".swar-slot-chip");
        all.forEach((el) => el.classList.remove("swar-slot-chip--selected"));
        btn.classList.add("swar-slot-chip--selected");

        this._setSelectedTime(time);
        this._log("Selected time:", time);
    },
});
